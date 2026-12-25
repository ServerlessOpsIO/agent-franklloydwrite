'''The scheduled function: one signed call to the agent for each firing of its rule, and nothing else.'''

import ast
import io
import json
from pathlib import Path

import pytest

from common.spec_implementation import logs, nudge, wakeup
from src.handlers.FollowSpecImplementation import function as fn

RULE = 'arn:aws:events:us-east-1:012345678910:rule/stack-spec-tick'
TICK = {'source': 'aws.events', 'detail-type': 'Scheduled Event', 'resources': [RULE], 'detail': {}}
RUNTIME = 'arn:aws:bedrock-agentcore:us-east-1:012345678910:runtime/agent'
SECRET = b'a-wake-up-secret-of-at-least-32-bytes'
SOURCE = 'stack.spec-implementation'
QUEUED = {'source': SOURCE, 'detail-type': nudge.DETAIL_TYPE, 'resources': [], 'detail': {}}
COUNTS = {'due': 3, 'advanced': 1, 'deferred': 1, 'waiting': 1, 'blocked': 0, 'skipped': 0, 'failed': 0}


class Context:
    function_name = 'FollowSpecImplementation'
    memory_limit_in_mb = 128
    invoked_function_arn = 'arn:aws:lambda:us-east-1:012345678910:function:FollowSpecImplementation'
    aws_request_id = '00000000-0000-0000-0000-000000000000'


class Agent:
    '''The agent, as the function calls it.'''

    def __init__(self):
        self.asked, self.status, self.body, self.error = [], 200, {'kind': 'wakeup', 'counts': COUNTS}, None

    def invoke_agent_runtime(self, **asked):
        self.asked.append(asked)
        if self.error:
            raise self.error
        body = self.body if isinstance(self.body, bytes) else json.dumps(self.body).encode()
        return {'statusCode': self.status, 'response': io.BytesIO(body)}


@pytest.fixture
def agent(monkeypatch):
    held = Agent()
    monkeypatch.setenv('SPEC_IMPLEMENTATION_ENABLED', 'true')
    monkeypatch.setenv(fn.ENV_RULE, RULE)
    monkeypatch.setenv(nudge.ENV_SOURCE, SOURCE)
    monkeypatch.setenv('AGENT_RUNTIME_ARN', RUNTIME)
    monkeypatch.setattr(wakeup, 'secret', lambda: SECRET)
    monkeypatch.setattr(fn, '_client', held)
    return held


def test_a_firing_wakes_the_agent_once_and_returns_its_counts(agent):
    assert fn.handler(TICK, Context()) == {'outcome': 'looked', **COUNTS}
    [asked] = agent.asked
    session, payload = asked['runtimeSessionId'], json.loads(asked['payload'])
    assert asked['agentRuntimeArn'] == RUNTIME and 33 <= len(session) <= 256
    # The agent takes it, for this session and no other.
    wakeup.verify(payload, session, SECRET, payload['wakeup']['issuedAt'])
    with pytest.raises(wakeup.Refused):
        wakeup.verify(payload, session + 'x', SECRET, payload['wakeup']['issuedAt'])


def test_a_run_that_was_queued_wakes_the_agent_just_the_same(agent):
    assert fn.handler({**QUEUED, 'detail': {'target': 'ExampleOrg/shop'}}, Context()) == {'outcome': 'looked', **COUNTS}
    [asked] = agent.asked
    assert set(json.loads(asked['payload'])) == {'wakeup'} and b'ExampleOrg' not in asked['payload']


@pytest.mark.parametrize('change', [{'source': 'other-stack.spec-implementation'}, {'source': None},
                                    {'detail-type': 'Another'}])
def test_another_deployment_s_queued_run_wakes_nobody(agent, change):
    assert fn.handler({**QUEUED, **change}, Context()) == {'outcome': 'event_refused'} and agent.asked == []


def test_each_firing_has_a_session_of_its_own(agent):
    fn.handler(TICK, Context())
    fn.handler(TICK, Context())
    first, second = agent.asked
    assert first['runtimeSessionId'] != second['runtimeSessionId'] and first['payload'] != second['payload']


def test_nothing_of_the_event_is_passed_on(agent):
    fn.handler({**TICK, 'detail': {'target': 'ExampleOrg/shop:specs/a'}, 'prompt': 'sdd-implement'}, Context())
    assert b'ExampleOrg' not in agent.asked[0]['payload'] and set(json.loads(agent.asked[0]['payload'])) == {'wakeup'}


@pytest.mark.parametrize('change', [
    {'source': 'someone'}, {'detail-type': 'Another'}, {'resources': ['arn:another']}, {'resources': [RULE, RULE]},
    {'resources': RULE}, {'source': None, 'httpMethod': 'POST', 'path': '/job'},
])
def test_anything_but_its_own_rule_wakes_nobody(agent, change):
    assert fn.handler({**TICK, **change}, Context()) == {'outcome': 'event_refused'}
    assert agent.asked == []


def test_it_does_nothing_where_the_workflow_is_off_or_not_set_up(agent, monkeypatch):
    monkeypatch.setattr(wakeup, 'secret', lambda: None)
    assert fn.handler(TICK, Context()) == {'outcome': 'not_set_up'}
    monkeypatch.delenv(fn.ENV_RULE)
    assert fn.handler(TICK, Context()) == {'outcome': 'event_refused'}
    monkeypatch.delenv('SPEC_IMPLEMENTATION_ENABLED')
    assert fn.handler(TICK, Context()) == {'outcome': 'disabled'}
    assert agent.asked == []


@pytest.mark.parametrize('status, body', [
    (403, {'kind': 'wakeup_refused'}), (500, {'kind': 'error'}), (200, b'not json'), (200, []),
    (200, {'kind': 'answer', 'text': 'hello', 'counts': COUNTS}), (200, {'kind': 'wakeup'}),
])
def test_an_answer_without_counts_is_none(agent, status, body):
    agent.status, agent.body = status, body
    assert fn.handler(TICK, Context())['outcome'] == 'no_answer' and len(agent.asked) == 1


def test_a_call_that_fails_is_not_repeated_and_is_logged_by_kind_only(agent, monkeypatch):
    lines = []
    monkeypatch.setattr(logs, '_sink', lambda event, facts: lines.append((event, facts)))
    agent.error = TimeoutError('SECRET payload')
    # It is not raised either: Lambda would call the function again.
    assert fn.handler(TICK, Context()) == {'outcome': 'no_answer', 'error': 'TimeoutError'}
    assert len(agent.asked) == 1 and lines == [('tick', {'outcome': 'no_answer', 'error': 'TimeoutError'})]


def test_only_numbers_by_known_names_are_kept_of_the_answer(agent):
    agent.body = {'kind': 'wakeup', 'counts': {**COUNTS, 'due': 'SOURCE', 'said': 'SOURCE', 'blocked': True}}
    result = fn.handler(TICK, Context())
    assert 'SOURCE' not in json.dumps(result) and 'due' not in result and 'blocked' not in result


def test_the_call_is_made_once_and_waited_for_within_the_function_s_time(monkeypatch):
    monkeypatch.setenv('AWS_DEFAULT_REGION', 'us-east-1')
    monkeypatch.setattr(fn, '_client', None)
    held = fn.client().meta.config
    assert held.retries['total_max_attempts'] == 1
    assert held.read_timeout == fn.WAIT_SECONDS and held.connect_timeout == fn.CONNECT_SECONDS


def test_it_has_no_part_of_the_workflow_that_does_any_work():
    source = Path(fn.__file__).read_text()
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported |= {f'{node.module}.{alias.name}' for alias in node.names}
    assert {name for name in imported if name.startswith('common')} == {
        'common.spec_implementation', 'common.spec_implementation.logs', 'common.spec_implementation.nudge',
        'common.spec_implementation.wakeup'}
