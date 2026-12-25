"""What the workflow logs: one line for each outcome, built only from named facts."""

import json

import pytest

from conftest import (ISSUE_REQUEST, REVIEWER, WRITER, blocked, complete, correct, first_group, head_of, second_group,
                      send, the_run)

ASK = "@implementer please add a regression test for the cart total"


@pytest.fixture
def lines():
    """Every line the workflow logs during the test, as (event, facts)."""
    from common.spec_implementation import logs
    kept, before = [], logs._sink
    logs.use(lambda event, facts: kept.append((event, facts)))
    yield kept
    logs.use(before)


def events(lines):
    return [event for event, _ in lines]


def test_a_line_holds_the_runs_ids_and_named_facts_and_nothing_else():
    from common.spec_implementation import logs
    from common.spec_implementation.state import Run
    run = Run(repository_id=1001, spec_dir="specs/a", run_id="r1", generation=2, state="watching")
    made = logs.line("unit_published", run, order=3, sha="a" * 40, mode="implementation", merged=False,
                     check="build  (ubuntu,\n3.14)", body="what a person wrote", token="ghs_SECRET",
                     reason="a sentence someone wrote, with spaces", step={"nested": "text"}, tasks=["T001", "no good"])
    assert made == {"event": "unit_published", "run_id": "r1", "generation": 2, "repository_id": 1001,
                    "spec_dir": "specs/a", "state": "watching", "order": 3, "sha": "a" * 40,
                    "mode": "implementation", "merged": False, "check": "build (ubuntu, 3.14)", "reason": None,
                    "step": None, "tasks": ["T001"]}
    assert logs.line("something a person typed")["event"] == "unnamed"


def test_a_line_is_printed_as_one_json_object_when_nobody_takes_it(capsys, monkeypatch):
    from common.spec_implementation import logs
    monkeypatch.setattr(logs._logger, "handlers", [])  # one made in another test prints to that test's output
    before = logs._sink
    logs.use(None)
    try:
        logs.outcome("tick", due=2, advanced=1)
    finally:
        logs.use(before)
    assert json.loads(capsys.readouterr().out) == {"event": "tick", "due": 2, "advanced": 1}


def test_logging_never_stops_the_work_it_reports_on():
    from common.spec_implementation import logs
    before = logs._sink
    logs.use(lambda event, facts: 1 / 0)
    try:
        logs.outcome("tick", due=1)
    finally:
        logs.use(before)


def test_every_step_of_a_delivery_is_logged_by_what_it_came_to(workflow, requester, tick, github, look, lines):
    github.require("build")
    assert workflow.handle(ISSUE_REQUEST, requester).code == "queued"
    tick()
    runner = workflow.runner
    assert runner.invoke()[0] == 200
    send(runner, first_group(), second_group(), complete())
    github.check(head_of(github), "build", "failure")
    look()
    correct(runner)
    github.check(head_of(github), "build", "success")
    look()
    [pull] = github.open_pulls()
    pull["reviewers"].append(dict(REVIEWER))
    asked = github.add_comment(pull["number"], ASK, REVIEWER)
    look()
    assert runner.invoke()[0] == 200
    pull["reviewers"].clear()
    send(runner, complete(changes={"src/cart.py": "TOTAL = 3\n"}))
    github.add_comment(pull["number"], ASK, WRITER)
    look()
    correct(runner, changes={"src/cart.py": "TOTAL = 4\n"})
    pull.update(state="closed", merged=True)
    look()

    seen = events(lines)
    order = ["issue_opening", "asked", "runner_started", "command_started", "unit_published", "unit_published", "work_complete",
             "pull_request_opened", "correction_started", "correction_published", "ready_for_review",
             "request_discarded", "correction_started", "correction_published", "pull_request_closed"]
    at = -1
    for event in order:
        assert event in seen[at + 1:], (event, seen)
        at = seen.index(event, at + 1)
    run = the_run(workflow)
    for event, facts in lines:
        if event not in ("asked", "issue_opening", "tick", "runner_request"):
            assert facts["run_id"] == run.run_id and facts["spec_dir"] == run.spec_dir
    discarded = dict(lines)["request_discarded"]
    assert (discarded["comment"], discarded["reason"]) == (asked["id"], "unauthorized")

    # Not a credential, not a file's content, not what a person wrote, not who they are.
    logged = json.dumps(lines)
    for never in ("ghs_", "TOTAL", "regression test", "sdd-implement https", "slack:T1:U1", "RECEIPT", "111.222"):
        assert never not in logged


def test_a_stop_and_a_refused_correction_are_logged_with_their_step_and_reason(workflow, begun, opened, github, look,
                                                                              lines):
    github.require("build")
    github.check(head_of(github), "build", "failure")
    look()
    assert workflow.runner.invoke()[0] == 200
    send(workflow.runner, blocked("validate", "tests_failed"))
    look()
    github.push("feature/checkout-flow", {"src/other.py": "X = 1\n"})
    look()

    by_event = {event: facts for event, facts in lines}
    assert (by_event["correction_failed"]["step"], by_event["correction_failed"]["reason"]) == (
        "validate", "tests_failed")
    assert by_event["check_unresolved"]["check"] == "build"
    assert (by_event["run_blocked"]["step"], by_event["run_blocked"]["reason"]) == ("pull_request", "diverged")
    assert by_event["run_blocked"]["state"] == "blocked"
