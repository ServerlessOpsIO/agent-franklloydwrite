"""The scheduled dispatcher."""

import pytest

from common.spec_implementation import BLOCKED, Blocked, IMPLEMENTING, QUEUED, WATCHING
from common.spec_implementation import dispatch, logs, state
from common.spec_implementation.github import Unavailable
from src.handlers.FollowSpecImplementation import function as fn

RULE = "arn:aws:events:us-east-1:012345678910:rule/stack-spec-implementation-tick"
TICK = {"source": "aws.events", "detail-type": "Scheduled Event", "resources": [RULE], "detail": {}}


class Workflow:
    """Stands in for the coordinator: a store, a clock, and a record of what it was told to stop."""

    def __init__(self, store, clock):
        self.store, self.clock, self.stopped = store, clock, []

    def stop(self, run, blocked):
        self.stopped.append((run.spec_dir, blocked.step, blocked.reason))
        run.state, run.blocker = BLOCKED, blocked.as_dict()
        self.store.save(run)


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


def test_an_unexpected_failure_is_logged_by_kind_only_and_tried_again_later(workflow, monkeypatch, clock):
    logged = []
    monkeypatch.setattr(logs, "_sink", lambda event, facts: logged.append((event, facts.get("error"), str(facts))))
    add(workflow, "a")

    def broken(wired, run):
        raise RuntimeError("a secret token ghs_ABC and a comment's text")

    monkeypatch.setattr(dispatch, "HANDLERS", {WATCHING: broken})
    assert dispatch.tick(workflow)["failed"] == 1
    assert ("run_failed", "RuntimeError") in [line[:2] for line in logged] and "ghs_ABC" not in str(logged)
    run = workflow.store.load(1001, "specs/a")
    assert run.due_at == clock() + 60 and run.lease_until is None


def test_a_state_nothing_is_connected_for_is_put_off_not_dropped(workflow, monkeypatch, clock):
    add(workflow, "a")
    monkeypatch.setattr(dispatch, "HANDLERS", {})
    assert dispatch.tick(workflow)["deferred"] == 1
    assert workflow.store.load(1001, "specs/a").due_at == clock() + 300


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


def test_an_event_that_is_not_the_rule_is_refused(monkeypatch, workflow, seen):
    monkeypatch.setenv("SPEC_IMPLEMENTATION_ENABLED", "true")
    monkeypatch.setenv(fn.ENV_RULE, RULE)
    monkeypatch.setattr(fn, "build", lambda: workflow)
    add(workflow, "a")
    forged = {"source": "aws.events", "detail-type": "Scheduled Event", "resources": ["arn:another"],
              "target": "ExampleOrg/shop:specs/a", "prompt": "sdd-implement ExampleOrg/shop:specs/a"}
    assert fn.handler(forged, Context())["statusCode"] == 400 and seen == []
    assert fn.handler(TICK, Context())["advanced"] == 1 and seen == ["specs/a"]
