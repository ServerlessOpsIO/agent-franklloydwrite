'''Wake the agent to follow spec implementations that are under way

This function is called by the scheduled rule, every few minutes, and by the
rule for the agent's own word that a run was just queued
(common/spec_implementation/nudge.py). It treats anything else as not for it.
It does one thing, the same for both: it calls the agent, in a
runtime session of its own, with a signed wake-up that says "look at what is
due" (common/spec_implementation/wakeup.py). The agent finds the work in its
own table and does it.

It has no way to do any of it here. It cannot read the workflow's records,
GitHub, Slack or a model, holds no key for them, and runs no repository's
code. Nothing of the event it is given is read beyond which rule it came from,
and nothing of it is passed on.

The agent is called once. A call that fails, or that outlasts what this waits
for, is not repeated: the runs are still due, and the next tick finds them.

Nothing here logs a wake-up. A log line is an outcome and counts.
'''

import json
import os
import uuid
from typing import Any, Dict, Optional

import boto3
from aws_lambda_powertools.logging import Logger
from botocore.config import Config

import common.spec_implementation as si
from common.spec_implementation import logs, nudge, wakeup

LOGGER = Logger(utc=True)


def _log(event: str, facts: Dict[str, Any]) -> None:
    '''Send one of the workflow's outcome lines through this function's logger.'''
    (LOGGER.error if facts.get('error') else LOGGER.info)(event, extra=facts)


# Every part of the workflow reports through common.spec_implementation.logs, which
# passes on only named facts: IDs, states, fixed words and counts.
logs.use(_log)

ENV_RULE = 'SPEC_IMPLEMENTATION_TICK_RULE_ARN'
CONNECT_SECONDS = 5
# How long this waits for the counts. The agent goes on with its tick whether or not anyone waits.
WAIT_SECONDS = 240
ANSWER_BYTES = 64 * 1024
COUNTS = ('due', 'advanced', 'deferred', 'waiting', 'blocked', 'skipped', 'failed')

_client: Optional[Any] = None


def client() -> Any:
    global _client
    if _client is None:
        _client = boto3.client('bedrock-agentcore', config=Config(
            read_timeout=WAIT_SECONDS, connect_timeout=CONNECT_SECONDS, retries={'total_max_attempts': 1}))
    return _client


def is_tick(event: Dict[str, Any]) -> bool:
    '''Say whether an event is this deployment's own scheduled rule firing.'''
    rule = os.environ.get(ENV_RULE)
    return bool(rule and event.get('source') == 'aws.events'
                and event.get('detail-type') == 'Scheduled Event'
                and event.get('resources') == [rule])


def _counts(body: Any) -> Optional[Dict[str, int]]:
    '''Return the counts in the agent's answer, or None when it holds none. Nothing else of it is kept.'''
    held = body.get('counts') if isinstance(body, dict) and body.get('kind') == 'wakeup' else None
    if not isinstance(held, dict):
        return None
    return {name: held[name] for name in COUNTS if type(held.get(name)) is int}


def wake() -> Dict[str, Any]:
    '''Wake the agent once. Return its counts, or one word for why there are none.'''
    secret = wakeup.secret()
    if not secret:
        return {'outcome': 'not_set_up'}
    session_id = f'spec-implementation-tick-{uuid.uuid4().hex}'
    counts, failed = None, None
    try:
        answer = client().invoke_agent_runtime(
            agentRuntimeArn=os.environ['AGENT_RUNTIME_ARN'],
            runtimeSessionId=session_id,
            payload=json.dumps(wakeup.envelope(secret, session_id)).encode('utf-8'),
            contentType='application/json',
            accept='application/json',
        )
        if answer.get('statusCode') in (None, 200):
            counts = _counts(json.loads(answer['response'].read(ANSWER_BYTES)))
    except Exception as error:  # pylint: disable=broad-except
        failed = type(error).__name__  # Its text may quote what was sent.
    if counts is None:
        return {'outcome': 'no_answer', **({'error': failed} if failed else {})}
    return {'outcome': 'looked', **counts}


@LOGGER.inject_lambda_context
def handler(event: Dict[str, Any], _context: Any) -> Dict[str, Any]:
    '''Event handler'''
    if not si.enabled():
        return {'outcome': 'disabled'}
    if not (is_tick(event) or nudge.is_one(event)):
        # Anything else is not this function's to act on: no target is ever taken from an event.
        logs.outcome('event_refused')
        return {'outcome': 'event_refused'}
    result = wake()
    logs.outcome('tick', **result)
    return result
