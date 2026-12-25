"""An attempt's one way to the coordinator: three questions, for one job."""

import hashlib
import json

import pytest

from common.spec_implementation import (Blocked, IMPLEMENTING, MODE_CI_CORRECTION, MODE_IMPLEMENTATION,
                                        TARGET_SKILL)
from common.spec_implementation import exchange as exchanges
from common.spec_implementation import jobs, review, state
from conftest import BRANCH, SKILL, SKILL_PATH, SLUG, SPEC_DIR, artifact

CHANGES = artifact({"src/cart.py": "TOTAL = 1\n"}).decode()
STARTED = {"command": "/speckit-implement", "skill_path": SKILL_PATH, "invoked": True,
           "skill_digest": hashlib.sha256(SKILL.encode()).hexdigest()}


class Coordinator:
    """Stands in for the coordinator: it keeps what the exchange hands it."""

    def __init__(self, store, clock):
        self.store, self.clock = store, clock
        self.started, self.results, self.failing = [], [], None

    def invoked(self, run, job):
        self.started.append(job["job_id"])

    def result(self, run, job, result):
        assert self.store.holds(run), "a result is handled by the worker that holds the run"
        if self.failing:
            raise self.failing
        self.results.append(result)
        return {"job_id": job["job_id"], "status": result["status"], "sha": "f" * 40}


@pytest.fixture
def coordinator(table, clock):
    return Coordinator(state.Store(table, clock), clock)


def give_job(coordinator, run, github, clock, mode=MODE_IMPLEMENTATION, scope=None):
    skill = {"path": SKILL_PATH, "digest": STARTED["skill_digest"]}
    run.job = jobs.issue(run, mode, github.branches["main"], skill, clock(), scope=scope)
    coordinator.store.save(run)
    return exchanges.Exchange(coordinator, 1001, SPEC_DIR, run.job["job_id"])


def stored(coordinator):
    return coordinator.store.load(1001, SPEC_DIR)


@pytest.fixture
def exchange(coordinator, github, clock):
    main = github.branches["main"]
    run = coordinator.store.create(state.Run(
        repository_id=1001, spec_dir=SPEC_DIR, repository=SLUG, state=IMPLEMENTING,
        planned_task_ids=["T001", "T002", "T003"],
        branch={"name": BRANCH, "starting_sha": main, "recorded_head": main}))
    return give_job(coordinator, run, github, clock)


def result(coordinator, **more):
    """A checkpoint as an attempt reports it."""
    run = stored(coordinator)
    return {"version": 1, "job_id": run.job["job_id"], "run_id": run.run_id, "generation": run.generation,
            "lease_epoch": run.job["lease_epoch"], "status": "checkpoint", "task_ids": ["T001"],
            "reference": run.job["scope"].get("reference"), "expected_parent": run.branch["recorded_head"],
            "validation": {"passed": True}, "blocker": None, "invocation": STARTED, "changes": CHANGES, **more}


def test_an_attempt_is_told_its_job_and_nothing_that_could_publish(exchange, coordinator, github):
    job, run = exchange.ask("job")["job"], stored(coordinator)
    assert job["command"] == TARGET_SKILL == "/speckit-implement"
    assert (job["mode"], job["branch"], job["spec_dir"]) == ("implementation", BRANCH, SPEC_DIR)
    assert job["checkout_sha"] == job["expected_parent"] == github.branches["main"]
    assert (job["run_id"], job["generation"], job["lease_epoch"]) == (run.run_id, 1, run.lease_epoch)
    shown = json.dumps(job).lower()
    for never in ("token", "secret", "ghs_", "private", "aws_", "https://"):
        assert never not in shown, never


def test_nothing_is_answered_once_the_job_has_run_out_of_time(exchange, coordinator, clock):
    body = result(coordinator)
    clock.advance(jobs.JOB_SECONDS + 1)
    for what in ("job", "invoked", "result"):
        assert exchange.ask(what, body) == {"error": "expired"}


def test_an_attempt_that_was_replaced_can_do_nothing_whatever_it_says(exchange, coordinator, github, clock):
    give_job(coordinator, stored(coordinator), github, clock)
    # Its body carries the new job's numbers. Which job it is, is not its to say.
    for what in ("job", "invoked", "result"):
        assert exchange.ask(what, result(coordinator)) == {"error": "wrong_job"}
    assert coordinator.results == []


def test_a_finished_job_takes_nothing_more(exchange, coordinator):
    body, run = result(coordinator), stored(coordinator)
    run.job["finished"] = True
    coordinator.store.save(run)
    for what in ("job", "invoked", "result"):
        assert exchange.ask(what, body) == {"error": "finished"}


def test_unknown_questions_and_bodies_that_are_not_objects_are_refused(exchange):
    assert exchange.ask("runs", {}) == {"error": "not_found"}
    for body in (None, "text", ["result"]):
        assert exchange.ask("result", body) == {"error": "bad_request"}


def test_the_start_of_the_command_is_recorded_once_with_what_was_started(exchange, coordinator, github):
    for _ in range(2):
        assert exchange.ask("invoked", {"invocation": STARTED}) == {"recorded": True}
    run = stored(coordinator)
    [evidence] = run.invocations
    assert evidence["command"] == "/speckit-implement" and evidence["mode"] == "implementation"
    assert evidence["skill_path"] == SKILL_PATH and evidence["checkout_sha"] == github.branches["main"]
    assert evidence["branch"] == BRANCH and evidence["job_id"] == run.job["job_id"]
    assert coordinator.started == [run.job["job_id"]]


@pytest.mark.parametrize("change, reason", [
    ({"command": "/specify-implement"}, "wrong_command"),   # a like-named command is not the command
    ({"command": "speckit-implement"}, "wrong_command"),
    ({"invoked": False}, "not_invoked"),
    ({"skill_path": ".claude/skills/specify-implement/SKILL.md"}, "wrong_skill"),
    ({"skill_digest": "0" * 64}, "wrong_skill_digest"),     # not the file that was pinned
])
def test_a_start_of_anything_but_the_pinned_command_is_not_a_start(exchange, coordinator, change, reason):
    assert exchange.ask("invoked", {"invocation": {**STARTED, **change}}) == {"error": reason}
    assert stored(coordinator).invocations == [] and coordinator.started == []


def test_a_result_is_handed_on_with_what_it_proposes_and_acknowledged(exchange, coordinator):
    exchange.ask("invoked", {"invocation": STARTED})
    assert exchange.ask("result", result(coordinator))["ack"]["sha"] == "f" * 40
    [held] = coordinator.results
    assert (held["status"], held["task_ids"], held["proposal"]) == ("checkpoint", ["T001"], CHANGES.encode())
    assert held["artifact"] == {"digest": hashlib.sha256(CHANGES.encode()).hexdigest()}
    assert stored(coordinator).lease_until is None  # the run is given up afterwards
    proposed = json.loads(CHANGES)["changes"][0]["content"]
    assert not any(proposed in kept for kept in coordinator.store.table.items.values())  # and none of it is kept


def test_work_is_not_taken_from_a_command_that_was_never_started(exchange, coordinator):
    assert exchange.ask("result", result(coordinator)) == {"error": "not_invoked"}
    assert coordinator.results == []


def test_a_blocker_met_before_the_command_could_start_is_taken(exchange, coordinator):
    body = result(coordinator, status="blocked", task_ids=[], invocation=None, changes=None,
                  blocker={"step": "invoke", "reason": "skill_missing"})
    assert "ack" in exchange.ask("result", body)
    assert coordinator.results[0]["blocker"] == {"step": "invoke", "reason": "skill_missing"}


@pytest.mark.parametrize("override, reason", [
    ({"lease_epoch": 99}, "stale_lease"), ({"generation": 7}, "wrong_generation"),
    ({"run_id": "another"}, "wrong_run_id"), ({"job_id": "another"}, "wrong_job"),
    ({"version": 2}, "wrong_version"), ({"status": "done"}, "wrong_status"),
    ({"task_ids": ["T001", "T001"]}, "bad_task_ids"), ({"task_ids": ["everything"]}, "bad_task_ids"),
    ({"expected_parent": "main"}, "bad_parent"), ({"validation": None}, "no_validation"),
    ({"validation": {"passed": "yes"}}, "no_validation"), ({"changes": None}, "no_artifact"),
    ({"changes": {"src/cart.py": "x"}}, "bad_changes"), ({"changes": "\ud800"}, "bad_changes"),
    ({"reference": {"check": "build"}}, "wrong_scope"),
    ({"invocation": {"command": "/specify-implement", "invoked": True}}, "wrong_command"),
    ({"status": "blocked", "blocker": {"step": "Validate", "reason": "the tests failed, see log"}}, "bad_blocker"),
])
def test_a_result_that_is_not_the_job_s_or_not_of_the_contract_s_shape_is_refused(
        exchange, coordinator, override, reason):
    exchange.ask("invoked", {"invocation": STARTED})
    assert exchange.ask("result", result(coordinator, **override)) == {"error": reason}
    assert coordinator.results == [] and stored(coordinator).lease_until is None


def test_more_than_the_most_is_refused_before_it_is_looked_at(exchange, coordinator, monkeypatch):
    exchange.ask("invoked", {"invocation": STARTED})
    monkeypatch.setattr(jobs, "MAX_ARTIFACT_BYTES", len(CHANGES) - 1)
    assert exchange.ask("result", result(coordinator)) == {"error": "too_large"}
    monkeypatch.setattr(jobs, "MAX_ARTIFACT_BYTES", 10)
    assert exchange.ask("result", result(coordinator, changes="\u00e9" * 6)) == {"error": "too_large"}


def test_a_correction_must_be_for_the_check_or_comment_the_job_was_given(exchange, coordinator, github, clock):
    exchange = give_job(coordinator, stored(coordinator), github, clock, MODE_CI_CORRECTION,
                        {"reference": {"check": "build"}})
    exchange.ask("invoked", {"invocation": STARTED})
    evidence = stored(coordinator).invocations[-1]
    assert evidence["mode"] == "ci_correction" and evidence["reference"] == {"check": "build"}
    for reference in ({"check": "lint"}, None):
        body = result(coordinator, task_ids=[], reference=reference)
        assert exchange.ask("result", body) == {"error": "wrong_scope"}
    assert "ack" in exchange.ask("result", result(coordinator, task_ids=[]))


def test_while_another_worker_has_the_run_it_may_be_asked_again(exchange, coordinator):
    exchange.ask("invoked", {"invocation": STARTED})
    coordinator.store.claim(stored(coordinator))
    assert exchange.ask("result", result(coordinator)) == {"error": exchanges.BUSY}
    assert exchanges.BUSY in exchanges.AGAIN and coordinator.results == []


@pytest.mark.parametrize("failing, answer", [
    (Blocked("push", "refused", why="cannot_write"),
     {"error": "blocked", "blocker": {"step": "push", "reason": "refused", "detail": {"why": "cannot_write"}}}),
    (review.Discarded("edited"), {"error": "discarded"}),
])
def test_a_result_the_coordinator_stops_on_is_answered_with_why(exchange, coordinator, failing, answer):
    exchange.ask("invoked", {"invocation": STARTED})
    coordinator.failing = failing
    assert exchange.ask("result", result(coordinator)) == answer
    assert stored(coordinator).lease_until is None
