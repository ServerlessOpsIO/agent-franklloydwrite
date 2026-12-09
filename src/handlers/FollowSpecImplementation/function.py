'''Follow spec implementations that are under way

This function is the workflow's coordinator outside a conversation. It is
called in two ways and treats anything else as not for it:

- By the scheduled rule, every few minutes. A tick carries no target and no
  text, and none is read from it: the function looks in the table for runs
  whose time has come and takes each one a step further. A tick is never a new
  request and never a consent.
- By the runner's broker address, with a job's token. It answers the four
  requests a runner may make, and passes the runner's calls to the model on
  with the key the runner is never given.

It does a bounded amount each time: a few runs, for a few minutes. A run it
cannot advance because GitHub could not be read is looked at again later,
after a wait that grows, or after as long as GitHub asked.

Nothing here logs a token, a request or response body, or anything read from
a repository, an issue or a comment. A log line is an outcome and IDs.
'''

import base64
import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Optional

from aws_lambda_powertools.logging import Logger

from common import spec_implementation as si
from common.spec_implementation import broker as brokers
from common.spec_implementation import logs
from common.spec_implementation.github import Unavailable
from common.spec_implementation.state import Conflict

LOGGER = Logger(utc=True)


def _log(event: str, facts: Dict[str, Any]) -> None:
    '''Send one of the workflow's outcome lines through this function's logger.'''
    (LOGGER.error if facts.get('error') else LOGGER.info)(event, extra=facts)


# Every part of the workflow reports through common.spec_implementation.logs, which
# passes on only named facts: IDs, states, fixed words and counts.
logs.use(_log)

ENV_RULE = 'SPEC_IMPLEMENTATION_TICK_RULE_ARN'
ENV_PROTECTED = 'SPEC_IMPLEMENTATION_PROTECTED_PATHS'  # paths no commit may touch, comma-separated

TICK_RUNS = 10          # runs looked at in one tick
TICK_SECONDS = 200      # no further run is begun after this long
BACKOFF_FIRST = 60
BACKOFF_MOST = 60 * 60
NO_HANDLER_SECONDS = 5 * 60

MODEL_API = 'https://api.anthropic.com'
MODEL_PATHS = ('/v1/messages', '/v1/messages/count_tokens')
MODEL_SECONDS = 270
MAX_BODY_BYTES = 2 * 1024 * 1024

# What takes a run in each state a step further: state -> callable(workflow, run).
# It is filled as the workflow's parts are connected, below.
HANDLERS: Dict[str, Callable[[Any, Any], None]] = {}


def connect() -> None:
    '''Connect each state to the part of the workflow that advances it.'''
    if HANDLERS:
        return
    from common.spec_implementation import delivery, start, watch
    HANDLERS.update({
        si.QUEUED: start.begin,
        si.IMPLEMENTING: delivery.follow,
        si.WATCHING: watch.follow,
        si.READY: watch.follow,
    })


# --- the scheduled tick -------------------------------------------------------


def defer(workflow: Any, run: Any, retry_after: Optional[float] = None) -> None:
    '''Put a run off: twice as long as last time, and no sooner than GitHub asked.'''
    held = workflow.store.again(run)
    if held is None or held.lease_epoch != run.lease_epoch:
        return
    held.backoff = min(max(held.backoff * 2, BACKOFF_FIRST), BACKOFF_MOST)
    held.due_at = workflow.clock() + max(held.backoff, retry_after or 0)
    try:
        workflow.store.save(held)
    except Conflict:
        return
    # Whatever the step changed in memory before it stopped is dropped: the run is as it is stored.
    vars(run).update(vars(held))


def advance(workflow: Any, run: Any) -> str:
    '''Take one held run a step further. Return how it went, as one word.'''
    handler = HANDLERS.get(run.state)
    if handler is None:
        defer(workflow, run, NO_HANDLER_SECONDS)
        return 'deferred'
    try:
        handler(workflow, run)
        return 'advanced'
    except Unavailable as unavailable:
        defer(workflow, run, unavailable.retry_after)
        return 'deferred'
    except si.Blocked as blocked:
        workflow.stop(run, blocked)
        return 'blocked'
    except Conflict:
        return 'skipped'  # someone else changed the run; they have it


def tick(workflow: Any, limit: int = TICK_RUNS, seconds: float = TICK_SECONDS) -> Dict[str, int]:
    '''Advance the runs that are due, within this tick's bounds. Return counts by outcome.'''
    store, clock = workflow.store, workflow.clock
    began = clock()
    cursor = store.cursor()
    runs, after = store.due(limit, cursor)
    if cursor is not None and not runs:
        runs, after = store.due(limit, None)  # the end was reached: begin again
    counts = {'due': len(runs), 'advanced': 0, 'deferred': 0, 'blocked': 0, 'skipped': 0, 'failed': 0}
    for found in runs:
        if clock() - began > seconds:
            after = None  # what is left is still due, and comes first next time
            break
        run = store.again(found)
        if run is None or run.state not in si.SCHEDULED or run.due_at is None or run.due_at > clock():
            counts['skipped'] += 1
            continue
        try:
            store.claim(run)
        except Conflict:
            counts['skipped'] += 1
            continue
        outcome = 'failed'
        try:
            outcome = advance(workflow, run)
        except Exception as error:  # pylint: disable=broad-except
            # Its text may quote what GitHub or a repository said, so only its kind is kept.
            logs.outcome('run_failed', run, error=type(error).__name__)
            defer(workflow, run)
        finally:
            store.release(run)
        counts[outcome] += 1
        logs.outcome('run_looked_at', run, outcome=outcome)
    store.set_cursor(after)
    return counts


def is_tick(event: Dict[str, Any]) -> bool:
    '''Say whether an event is this deployment's own scheduled rule firing.'''
    rule = os.environ.get(ENV_RULE)
    return bool(rule and event.get('source') == 'aws.events'
                and event.get('detail-type') == 'Scheduled Event'
                and event.get('resources') == [rule])


# --- the runner's broker ------------------------------------------------------


def _answer(status: int, body: Any, content_type: str = 'application/json') -> Dict[str, Any]:
    if isinstance(body, bytes):
        # The model answers in text. It is passed on as text, so that the API
        # in front of this function hands the runner exactly what was sent.
        try:
            return {'statusCode': status, 'headers': {'Content-Type': content_type}, 'body': body.decode('utf-8')}
        except UnicodeDecodeError:
            return {'statusCode': status, 'headers': {'Content-Type': content_type},
                    'body': base64.b64encode(body).decode('ascii'), 'isBase64Encoded': True}
    return {'statusCode': status, 'headers': {'Content-Type': content_type}, 'body': json.dumps(body)}


def _token(headers: Dict[str, str]) -> Optional[str]:
    '''Return the job's token from a request. A model call may carry it as its key.'''
    value = headers.get('authorization') or ''
    if value.lower().startswith('bearer '):
        return value[len('bearer '):].strip()
    return headers.get('x-api-key')


def _body(event: Dict[str, Any]) -> Optional[bytes]:
    raw = event.get('body')
    if raw is None:
        return None
    data = base64.b64decode(raw) if event.get('isBase64Encoded') else raw.encode('utf-8')
    if len(data) > MAX_BODY_BYTES:
        raise ValueError('too large')
    return data


def send_to_model(path: str, headers: Dict[str, str], body: bytes, timeout: float):
    '''Make one call to the model's API. Return (status, content type, body).'''
    request = urllib.request.Request(MODEL_API + path, data=body, method='POST', headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.headers.get('Content-Type', 'application/json'), response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get('Content-Type', 'application/json'), error.read()


def model_call(workflow: Any, path: str, headers: Dict[str, str], data: Optional[bytes],
               send: Callable = send_to_model) -> Dict[str, Any]:
    '''Pass a runner's call to the model on, with the key the runner does not have.

    Only the calls a model session makes are passed, and only for the model
    this deployment uses. The call and its answer are not read further and
    not logged.
    '''
    route = path[len('/model'):]
    if route not in MODEL_PATHS:
        return _answer(404, {'error': 'not_found'})
    try:
        asked = json.loads(data or b'')
    except ValueError:
        asked = None
    if not isinstance(asked, dict):
        return _answer(400, {'error': 'bad_request'})
    if asked.get('model') != workflow.model_id:
        return _answer(403, {'error': 'model_not_allowed'})
    key = workflow.model_key()
    if not key:
        return _answer(503, {'error': 'model_unavailable'})
    sent = {'x-api-key': key, 'content-type': 'application/json',
            'anthropic-version': headers.get('anthropic-version', '2023-06-01')}
    if headers.get('anthropic-beta'):
        sent['anthropic-beta'] = headers['anthropic-beta']
    answered = None
    try:
        answered = send(route, sent, data, MODEL_SECONDS)
    except Exception:  # pylint: disable=broad-except
        pass  # An error here can quote the request.
    if answered is None:
        return _answer(502, {'error': 'model_unavailable'})
    status, content_type, body = answered
    return _answer(status, body, content_type)


def http(workflow: Any, event: Dict[str, Any], send: Callable = send_to_model) -> Dict[str, Any]:
    '''Answer one request from a runner.'''
    headers = {name.lower(): value for name, value in (event.get('headers') or {}).items()
               if isinstance(value, str)}
    method, path, held = event.get('httpMethod'), event.get('path') or '', _token(headers)
    try:
        data = _body(event)
    except ValueError:
        return _answer(413, {'error': 'too_large'})
    if path.startswith('/model/'):
        try:
            workflow.broker.authenticate(held)
        except brokers.Denied as denied:
            return _answer(denied.status, {'error': denied.reason})
        if method != 'POST':
            return _answer(404, {'error': 'not_found'})
        return model_call(workflow, path, headers, data, send)
    body = None
    if data:
        try:
            body = json.loads(data)
        except ValueError:
            return _answer(400, {'error': 'bad_request'})
    status, answer = workflow.broker.handle(method, path, held, body)
    refused = answer.get('error') if isinstance(answer, dict) else None
    logs.outcome('runner_request', method=method, path=path if path in brokers.PATHS else 'other',
                 status=status, reason=refused)
    return _answer(status, answer)


def is_http(event: Dict[str, Any]) -> bool:
    return isinstance(event.get('httpMethod'), str) and isinstance(event.get('requestContext'), dict)


# --- this deployment's workflow -----------------------------------------------

_workflow: Optional[Any] = None


class Fargate:
    '''Starts a runner for a job: one task, in the closed network, with the job's token and nothing else.'''

    def __init__(self, client: Any = None):
        self._client = client

    def client(self) -> Any:
        if self._client is None:
            import boto3
            self._client = boto3.client('ecs')
        return self._client

    def __call__(self, job: Dict[str, Any], token: str) -> bool:
        try:
            answer = self.client().run_task(
                cluster=os.environ['SPEC_RUNNER_CLUSTER'],
                taskDefinition=os.environ['SPEC_RUNNER_TASK_DEFINITION'],
                launchType='FARGATE', count=1,
                # The same job started twice is one task.
                clientToken=job['job_id'], startedBy=job['job_id'][:36],
                networkConfiguration={'awsvpcConfiguration': {
                    'subnets': os.environ['SPEC_RUNNER_SUBNETS'].split(','),
                    'securityGroups': [os.environ['SPEC_RUNNER_SECURITY_GROUP']],
                    'assignPublicIp': 'DISABLED'}},
                overrides={'containerOverrides': [{'name': 'runner', 'environment': [
                    {'name': 'BROKER_URL', 'value': os.environ['SPEC_RUNNER_BROKER_URL']},
                    {'name': 'JOB_TOKEN', 'value': token},
                    {'name': 'MODEL_ID', 'value': os.environ['MODEL_ID']},
                ]}]},
            )
            return bool(answer.get('tasks')) and not answer.get('failures')
        except Exception:  # pylint: disable=broad-except
            return False


def notify(reply_context: Dict[str, Any], code: str, detail: Dict[str, Any]) -> bool:
    '''Tell the requester something outside a reply, where they asked. Return whether they were told.'''
    from common.spec_implementation import wording
    if reply_context.get('kind') != 'slack' or not os.environ.get('SLACK_BOT_TOKEN_SECRET_ARN'):
        return False
    from common.slack import api
    return api.post(reply_context.get('channel'), reply_context.get('thread'), wording.notice(code, detail))


def _secret(name: str) -> Optional[str]:
    held = None
    try:
        import boto3
        held = boto3.client('secretsmanager').get_secret_value(SecretId=os.environ[name])['SecretString']
    except Exception:  # pylint: disable=broad-except
        pass  # Its text may name the secret.
    return (held or '').strip() or None


def build() -> Any:
    '''Return this deployment's workflow, made once for the life of the process.'''
    global _workflow
    if _workflow is None:
        from common.spec_implementation import github as transport
        from common.spec_implementation import state
        from common.spec_implementation.start import Workflow
        connect()
        secret = _secret('SPEC_IMPLEMENTATION_BROKER_SECRET_ARN')
        if not secret:
            raise RuntimeError('no broker secret')
        made = Workflow(
            store=state.Store(state.DynamoTable(os.environ['SPEC_IMPLEMENTATION_TABLE']), time.time),
            app=transport.ImplementationApp(os.environ['GITHUB_ORG']),
            artifacts=brokers.S3Artifacts(os.environ['SPEC_IMPLEMENTATION_ARTIFACT_BUCKET']),
            launch=Fargate(), notify=notify, clock=time.time,
            repositories=transport.approved(), secret=secret.encode('utf-8'))
        made.broker = brokers.Broker(made)
        made.protected = tuple(part.strip() for part in os.environ.get(ENV_PROTECTED, '').split(',') if part.strip())
        made.model_id = os.environ.get('MODEL_ID')
        made.model_key = lambda: _secret('ANTHROPIC_API_KEY_SECRET_ARN')
        _workflow = made
    return _workflow


@LOGGER.inject_lambda_context
def handler(event: Dict[str, Any], _context: Any) -> Dict[str, Any]:
    '''Event handler'''
    if not si.enabled():
        return {'statusCode': 404, 'body': json.dumps({'error': 'disabled'})}
    if is_tick(event):
        counts = tick(build())
        logs.outcome('tick', **counts)
        return counts
    if is_http(event):
        return http(build(), event)
    # Anything else is not this function's to act on: no target is ever taken from an event.
    logs.outcome('event_refused')
    return {'statusCode': 400, 'body': json.dumps({'error': 'unknown_event'})}
