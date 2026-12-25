"""The scheduled dispatcher and the runner's HTTP door."""

import base64
import json

import pytest

from common.spec_implementation import BLOCKED, Blocked, IMPLEMENTING, QUEUED, WATCHING
from common.spec_implementation import broker as brokers
from common.spec_implementation import dispatch, state
from common.spec_implementation.github import Unavailable
from src.handlers.FollowSpecImplementation import function as fn

RULE = "arn:aws:events:us-east-1:012345678910:rule/stack-spec-implementation-tick"
TICK = {"source": "aws.events", "detail-type": "Scheduled Event", "resources": [RULE], "detail": {}}


class Workflow:
    """Stands in for the coordinator: a store, a clock, and a record of what it was told to stop."""

    def __init__(self, store, clock):
        self.store, self.clock, self.stopped = store, clock, []
        self.model_id, self.key = "claude-test-model", "sk-the-real-key"

    def stop(self, run, blocked):
        self.stopped.append((run.spec_dir, blocked.step, blocked.reason))
        run.state, run.blocker = BLOCKED, blocked.as_dict()
        self.store.save(run)

    def model_key(self):
        return self.key


@pytest.fixture
def workflow(table, clock):
    return Workflow(state.Store(table, clock), clock)


@pytest.fixture
def seen(monkeypatch, workflow):
    """Handlers that record the runs they were given and put each off by five minutes."""
    calls = []

    def handle(wired, run):
        assert wired.store.holds(run), "a run is advanced only by the worker that holds it"
        calls.append(run.spec_dir)
        run.backoff, run.due_at = 0, wired.clock() + 300
        wired.store.save(run)

    monkeypatch.setattr(dispatch, "HANDLERS", {QUEUED: handle, WATCHING: handle, IMPLEMENTING: handle})
    return calls


def add(workflow, name, status=WATCHING, due=-1, **more):
    return workflow.store.create(state.Run(repository_id=1001, spec_dir=f"specs/{name}", state=status,
                                           due_at=workflow.clock() + due, **more))


def test_a_tick_advances_the_runs_that_are_due_and_no_others(workflow, seen, clock):
    add(workflow, "a")
    add(workflow, "later", due=600)
    add(workflow, "waiting", status="awaiting_consent")
    add(workflow, "stopped", status=BLOCKED)
    counts = dispatch.tick(workflow)
    assert seen == ["specs/a"] and counts["advanced"] == 1 and counts["due"] == 1
    assert workflow.store.load(1001, "specs/a").lease_until is None  # given up afterwards
    assert dispatch.tick(workflow)["due"] == 0  # a second tick at once finds nothing to do
    clock.advance(301)
    dispatch.tick(workflow)
    assert seen == ["specs/a", "specs/a"]


def test_a_tick_takes_its_work_from_the_table_and_nothing_from_the_event(monkeypatch):
    monkeypatch.setenv(fn.ENV_RULE, RULE)
    assert fn.is_tick(TICK)
    assert dispatch.tick.__code__.co_varnames[:3] == ("workflow", "limit", "seconds")  # no event reaches it
    for other in ({**TICK, "resources": ["arn:aws:events:us-east-1:012345678910:rule/another"]},
                  {**TICK, "resources": [RULE, "arn:another"]}, {**TICK, "source": "a.person"},
                  {**TICK, "detail-type": "sdd-implement"}, {"target": "ExampleOrg/shop:specs/x"}, {}):
        assert not fn.is_tick(other)
    monkeypatch.delenv(fn.ENV_RULE)
    assert not fn.is_tick(TICK)


def test_a_run_another_worker_holds_is_left_alone(workflow, seen):
    held = add(workflow, "a")
    workflow.store.claim(held)
    assert dispatch.tick(workflow)["skipped"] == 1 and seen == []


def test_work_per_tick_is_bounded_and_goes_on_where_it_stopped(workflow, seen, monkeypatch):
    for number in range(5):
        add(workflow, f"s{number}", due=-10 + number)
    # Two of them cannot be taken; they must not keep the others from their turn.
    for name in ("s0", "s1"):
        workflow.store.claim(workflow.store.load(1001, f"specs/{name}"))
    assert dispatch.tick(workflow, limit=2)["skipped"] == 2 and seen == []
    assert workflow.store.cursor() is not None
    dispatch.tick(workflow, limit=2)
    assert seen == ["specs/s2", "specs/s3"]
    dispatch.tick(workflow, limit=2)
    dispatch.tick(workflow, limit=2)  # the end was reached, so it begins again
    assert "specs/s4" in seen


def test_no_run_is_begun_after_the_tick_s_time_is_spent(workflow, clock, monkeypatch):
    for number in range(3):
        add(workflow, f"s{number}", due=-10 + number)
    done = []

    def slow(wired, run):
        done.append(run.spec_dir)
        clock.advance(150)
        run.due_at = clock() + 300
        wired.store.save(run)

    monkeypatch.setattr(dispatch, "HANDLERS", {WATCHING: slow})
    dispatch.tick(workflow, seconds=200)
    assert done == ["specs/s0", "specs/s1"]
    assert workflow.store.cursor() is None and len(workflow.store.due(10)[0]) == 1


def test_a_run_github_could_not_be_read_for_waits_longer_each_time(workflow, clock, monkeypatch):
    add(workflow, "a")
    waits = iter([None, None, 7200, None])

    def unreadable(wired, run):
        run.pr = {"number": 1}  # a half-made change in memory must not be kept
        raise Unavailable("unavailable", next(waits))

    monkeypatch.setattr(dispatch, "HANDLERS", {WATCHING: unreadable})
    seen = []
    for _ in range(4):
        assert dispatch.tick(workflow)["deferred"] == 1
        run = workflow.store.load(1001, "specs/a")
        seen.append(run.due_at - clock())
        assert run.pr is None and run.state == WATCHING and run.lease_until is None
        clock.advance(run.due_at - clock() + 1)
    assert seen == [60, 120, 7200, 480]  # twice as long each time, and never sooner than GitHub asked


def test_a_blocker_that_escapes_is_recorded_and_the_run_is_not_called_done(workflow, monkeypatch):
    add(workflow, "a", status=QUEUED)

    def blocked(wired, run):
        raise Blocked("branch", "not_owned")

    monkeypatch.setattr(dispatch, "HANDLERS", {QUEUED: blocked})
    assert dispatch.tick(workflow)["blocked"] == 1
    assert workflow.stopped == [("specs/a", "branch", "not_owned")]
    assert workflow.store.load(1001, "specs/a").state == BLOCKED


def test_an_unexpected_failure_is_logged_by_kind_only_and_tried_again_later(workflow, monkeypatch, caplog, clock):
    add(workflow, "a")

    def broken(wired, run):
        raise RuntimeError("a secret token ghs_ABC and a comment's text")

    monkeypatch.setattr(dispatch, "HANDLERS", {WATCHING: broken})
    assert dispatch.tick(workflow)["failed"] == 1
    logged = " ".join(repr(vars(record)) for record in caplog.records)
    assert "ghs_ABC" not in logged and "'error': 'RuntimeError'" in logged
    run = workflow.store.load(1001, "specs/a")
    assert run.due_at == clock() + 60 and run.lease_until is None


def test_a_state_nothing_is_connected_for_is_put_off_not_dropped(workflow, monkeypatch, clock):
    add(workflow, "a")
    monkeypatch.setattr(dispatch, "HANDLERS", {})
    assert dispatch.tick(workflow)["deferred"] == 1
    assert workflow.store.load(1001, "specs/a").due_at == clock() + 300


# --- the runner's door --------------------------------------------------------


class Broker:
    def __init__(self):
        self.asked, self.denied = [], None

    def authenticate(self, held):
        if self.denied or held != "the-job-token":
            raise self.denied or brokers.Denied(401, "unauthorized")
        return object(), {"job_id": "j1"}

    def handle(self, method, path, held, body):
        self.asked.append((method, path, held, body))
        return 200, {"ok": True}


def request(method, path, body=None, headers=None, encoded=False):
    headers = {"Authorization": "Bearer the-job-token"} if headers is None else headers
    raw = None if body is None else (body if isinstance(body, str) else json.dumps(body))
    if encoded:
        raw = base64.b64encode(raw.encode()).decode()
    return {"httpMethod": method, "path": path, "requestContext": {"stage": "x"}, "body": raw,
            "isBase64Encoded": encoded, "headers": headers}


@pytest.fixture
def door(workflow):
    workflow.broker = Broker()
    return workflow


def test_a_runner_s_request_is_handed_to_the_broker_with_its_token(door):
    answer = fn.http(door, request("POST", "/result", {"status": "blocked"}, encoded=True))
    assert door.broker.asked == [("POST", "/result", "the-job-token", {"status": "blocked"})]
    assert answer == {"statusCode": 200, "headers": {"Content-Type": "application/json"}, "body": '{"ok": true}'}
    fn.http(door, request("GET", "/job", headers={}))
    assert door.broker.asked[-1] == ("GET", "/job", None, None)  # the broker refuses it; nothing is assumed here


def test_a_body_that_is_not_json_or_is_too_large_is_refused(door):
    assert fn.http(door, request("POST", "/result", "not json"))["statusCode"] == 400
    assert fn.http(door, request("POST", "/result", "x" * (fn.MAX_BODY_BYTES + 1)))["statusCode"] == 413
    assert door.broker.asked == []


def model_request(model="claude-test-model", headers=None, path="/model/v1/messages"):
    held = {"x-api-key": "the-job-token", "anthropic-version": "2023-06-01", "anthropic-beta": "a-beta",
            "X-Forwarded-For": "10.0.0.1", **(headers or {})}
    return request("POST", path, {"model": model, "messages": [{"role": "user", "content": "SOURCE"}]}, held)


def test_a_model_call_is_passed_on_with_the_key_the_runner_never_had(door):
    sent = []

    def send(path, headers, body, timeout):
        sent.append((path, headers, json.loads(body)))
        return 200, "text/event-stream", b"event: message_stop\n\n"

    answer = fn.http(door, model_request(), send)
    [(path, headers, body)] = sent
    assert path == "/v1/messages" and body["model"] == "claude-test-model"
    assert headers == {"x-api-key": "sk-the-real-key", "content-type": "application/json",
                       "anthropic-version": "2023-06-01", "anthropic-beta": "a-beta"}
    assert answer == {"statusCode": 200, "headers": {"Content-Type": "text/event-stream"},
                      "body": "event: message_stop\n\n"}
    assert "sk-the-real-key" not in json.dumps(answer)


def test_only_a_job_s_runner_may_call_the_model_and_only_this_deployment_s_model(door):
    def send(*_):
        raise AssertionError("nothing may be sent")

    assert fn.http(door, model_request(headers={"x-api-key": "sk-the-real-key"}), send)["statusCode"] == 401
    assert fn.http(door, model_request(headers={"x-api-key": ""}), send)["statusCode"] == 401
    assert json.loads(fn.http(door, model_request(model="another-model"), send)["body"]) == {
        "error": "model_not_allowed"}
    assert fn.http(door, model_request(path="/model/v1/files"), send)["statusCode"] == 404
    assert fn.http(door, model_request(path="/model/v1/messages/../../admin"), send)["statusCode"] == 404
    assert fn.http(door, {**model_request(), "httpMethod": "GET"}, send)["statusCode"] == 404
    door.broker.denied = brokers.Denied(409, "wrong_job")
    assert fn.http(door, model_request(), send)["statusCode"] == 409


def test_a_model_call_that_fails_says_so_without_its_error(door):
    def send(*_):
        raise RuntimeError("the request body: SOURCE")

    answer = fn.http(door, model_request(), send)
    assert answer["statusCode"] == 502 and "SOURCE" not in answer["body"]
    door.key = None
    assert fn.http(door, model_request(), send)["statusCode"] == 503


# --- what a runner is started with (spec 005) -----------------------------------


class Ecs:
    def __init__(self):
        self.started = []

    def run_task(self, **asked):
        self.started.append(asked)
        return {"tasks": [{"taskArn": "arn:task"}], "failures": []}


def test_a_runner_is_given_its_job_and_nothing_of_the_app(monkeypatch):
    held = {"GITHUB_APP_CLIENT_ID": "Iv23liSHARED", "GITHUB_APP_KEY_SECRET_ARN": "arn:shared-app-key"}
    for name, value in {**held, "SPEC_RUNNER_CLUSTER": "cluster", "SPEC_RUNNER_TASK_DEFINITION": "task:1",
                        "SPEC_RUNNER_SUBNETS": "subnet-a,subnet-b", "SPEC_RUNNER_SECURITY_GROUP": "sg-1",
                        "SPEC_RUNNER_BROKER_URL": "https://broker.test/runner", "MODEL_ID": "claude-test-model",
                        "SPEC_IMPLEMENTATION_BROKER_SECRET_ARN": "arn:broker"}.items():
        monkeypatch.setenv(name, value)
    ecs = Ecs()
    assert fn.Fargate(ecs)({"job_id": "j1"}, "the-job-token") is True

    [asked] = ecs.started
    # No role is changed for the task, and its container is given three things.
    assert asked["overrides"] == {"containerOverrides": [{"name": "runner", "environment": [
        {"name": "BROKER_URL", "value": "https://broker.test/runner"},
        {"name": "JOB_TOKEN", "value": "the-job-token"},
        {"name": "MODEL_ID", "value": "claude-test-model"}]}]}
    for never in (*held, *held.values(), "arn:broker", "PRIVATE KEY"):
        assert never not in json.dumps(asked), never


# --- the handler --------------------------------------------------------------


class Context:
    function_name = "FollowSpecImplementation"
    memory_limit_in_mb = 128
    invoked_function_arn = "arn:aws:lambda:us-east-1:012345678910:function:FollowSpecImplementation"
    aws_request_id = "00000000-0000-0000-0000-000000000000"


def test_with_the_feature_off_the_function_does_nothing(monkeypatch):
    monkeypatch.delenv("SPEC_IMPLEMENTATION_ENABLED", raising=False)
    monkeypatch.setattr(fn, "build", lambda: (_ for _ in ()).throw(AssertionError("nothing is built")))
    assert fn.handler(TICK, Context())["statusCode"] == 404


def test_an_event_that_is_neither_the_rule_nor_a_runner_is_refused(monkeypatch, workflow, seen):
    monkeypatch.setenv("SPEC_IMPLEMENTATION_ENABLED", "true")
    monkeypatch.setenv(fn.ENV_RULE, RULE)
    monkeypatch.setattr(fn, "build", lambda: workflow)
    add(workflow, "a")
    forged = {"source": "aws.events", "detail-type": "Scheduled Event", "resources": ["arn:another"],
              "target": "ExampleOrg/shop:specs/a", "prompt": "sdd-implement ExampleOrg/shop:specs/a"}
    assert fn.handler(forged, Context())["statusCode"] == 400 and seen == []
    assert fn.handler(TICK, Context())["advanced"] == 1 and seen == ["specs/a"]
