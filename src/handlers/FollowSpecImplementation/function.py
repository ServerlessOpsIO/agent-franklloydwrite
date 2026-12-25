'''Follow spec implementations that are under way

This function is the workflow's coordinator outside a conversation. It is
called by the scheduled rule, every few minutes, and treats anything else as
not for it. A tick carries no target and no text, and none is read from it:
the function looks in the table for runs whose time has come and takes each
one a step further. A tick is never a new request and never a consent.

It does a bounded amount each time: a few runs, for a few minutes. A run it
cannot advance because GitHub could not be read is looked at again later,
after a wait that grows, or after as long as GitHub asked.

Nothing here logs a token, a request or response body, or anything read from
a repository, an issue or a comment. A log line is an outcome and IDs.
'''

import json
import os
import time
from typing import Any, Dict, Optional

from aws_lambda_powertools.logging import Logger

from common import spec_implementation as si
from common.spec_implementation import dispatch, logs

LOGGER = Logger(utc=True)


def _log(event: str, facts: Dict[str, Any]) -> None:
    '''Send one of the workflow's outcome lines through this function's logger.'''
    (LOGGER.error if facts.get('error') else LOGGER.info)(event, extra=facts)


# Every part of the workflow reports through common.spec_implementation.logs, which
# passes on only named facts: IDs, states, fixed words and counts.
logs.use(_log)

ENV_RULE = 'SPEC_IMPLEMENTATION_TICK_RULE_ARN'
ENV_PROTECTED = 'SPEC_IMPLEMENTATION_PROTECTED_PATHS'  # paths no commit may touch, comma-separated

def is_tick(event: Dict[str, Any]) -> bool:
    '''Say whether an event is this deployment's own scheduled rule firing.'''
    rule = os.environ.get(ENV_RULE)
    return bool(rule and event.get('source') == 'aws.events'
                and event.get('detail-type') == 'Scheduled Event'
                and event.get('resources') == [rule])


# --- this deployment's workflow -----------------------------------------------

_workflow: Optional[Any] = None


def notify(reply_context: Dict[str, Any], code: str, detail: Dict[str, Any]) -> bool:
    '''Tell the requester something outside a reply, where they asked. Return whether they were told.'''
    from common.spec_implementation import wording
    if reply_context.get('kind') != 'slack' or not os.environ.get('SLACK_BOT_TOKEN_SECRET_ARN'):
        return False
    from common.slack import api
    return api.post(reply_context.get('channel'), reply_context.get('thread'), wording.notice(code, detail))


def build() -> Any:
    '''Return this deployment's workflow, made once for the life of the process.'''
    global _workflow
    if _workflow is None:
        from common.spec_implementation import github as transport
        from common.spec_implementation import state
        from common.spec_implementation.start import Workflow
        dispatch.connect()
        made = Workflow(
            store=state.Store(state.DynamoTable(os.environ['SPEC_IMPLEMENTATION_TABLE']), time.time),
            app=transport.ImplementationApp(os.environ['GITHUB_ORG']),
            executor=None, notify=notify, clock=time.time, repositories=transport.approved())
        made.protected = tuple(part.strip() for part in os.environ.get(ENV_PROTECTED, '').split(',') if part.strip())
        _workflow = made
    return _workflow


@LOGGER.inject_lambda_context
def handler(event: Dict[str, Any], _context: Any) -> Dict[str, Any]:
    '''Event handler'''
    if not si.enabled():
        return {'statusCode': 404, 'body': json.dumps({'error': 'disabled'})}
    if is_tick(event):
        counts = dispatch.tick(build())
        logs.outcome('tick', **counts)
        return counts
    # Anything else is not this function's to act on: no target is ever taken from an event.
    logs.outcome('event_refused')
    return {'statusCode': 400, 'body': json.dumps({'error': 'unknown_event'})}
