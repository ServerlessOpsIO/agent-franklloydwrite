"""An attempt that is gone without a word: what it left is settled, and none of its work is begun again.

The machine an attempt runs on can go at any moment. Its lease lapses, and
the next look finds that out. Whatever is on GitHub by then is made to match
the run's record; the command is started again only when the requester says so.
"""

import pytest

from common.spec_implementation import BLOCKED, IMPLEMENTING, READY, WATCHING, delivery, watch
from common.spec_implementation import journal as journals
from common.spec_implementation.state import ATTEMPT_SECONDS, LEASE_SECONDS
from conftest import (BRANCH, ISSUE_REQUEST, RESUME, complete, correction, first_group, head_of, marks,
                      second_group, send, taken, the_run)

GONE = max(ATTEMPT_SECONDS, LEASE_SECONDS) + 1


class Died(BaseException):
    """The machine is gone: nothing is cleaned up, and no lease is given back."""


@pytest.fixture
def dies(workflow, monkeypatch):
    """Have the agent's machine go when it reaches a function, during what `doing` does."""
    def now(module, name, doing):
        with monkeypatch.context() as patched:
            def die(*_, **__):
                raise Died()
            patched.setattr(module, name, die)
            patched.setattr(workflow.store, "release", lambda run: None)
            with pytest.raises(Died):
                doing()
        workflow.runner.dead = True
    return now


def stopped_at(workflow):
    run = the_run(workflow)
    assert run.state == BLOCKED
    return run.blocker["step"], run.blocker["reason"]


def test_a_living_attempt_is_left_alone_however_long_it_takes(workflow, begun, look, clock):
    for _ in range(20):
        look()
        run = the_run(workflow)
        assert run.state == IMPLEMENTING and clock() < run.due_at <= clock() + ATTEMPT_SECONDS
    assert len(begun.launched) == 1


def test_an_attempt_that_is_gone_is_noticed_within_minutes_and_not_started_again(workflow, begun, look, notices):
    begun.dead = True
    look(GONE)
    assert stopped_at(workflow) == ("implement", "interrupted") and notices.codes() == ["started", "blocked"]
    for _ in range(3):
        look(3600)
    assert len(begun.launched) == 1 and notices.codes() == ["started", "blocked"]


def test_one_that_is_gone_before_it_started_the_command_is_said_to_be(workflow, requester, tick, look):
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    workflow.runner.dead = True
    look(GONE)
    assert stopped_at(workflow) == ("invoke", "interrupted") and len(workflow.runner.launched) == 1


def test_what_was_published_stays_and_an_explicit_resume_goes_on_from_there(
        workflow, begun, github, look, requester, tick):
    send(begun, first_group())
    begun.dead = True
    look(GONE)
    assert stopped_at(workflow) == ("implement", "interrupted")
    published, old = head_of(github), begun.launched[-1]
    assert [commit["task_ids"] for commit in the_run(workflow).commits] == [["T001"]]

    # Asking again is answered with a question, and only its answer goes on.
    assert workflow.handle(ISSUE_REQUEST, requester).code == "awaiting_consent"
    tick()
    assert len(begun.launched) == 1
    assert workflow.handle(RESUME, requester).code == "queued"
    tick()
    assert len(begun.launched) == 2 and taken(begun.invoke())
    assert begun.job()["checkout_sha"] == published
    # The one that was gone comes back, and is not listened to.
    assert send(begun, second_group(job_id=old))[0] == {"error": "wrong_job"}
    assert taken(send(begun, second_group(), complete())[-1])
    assert len(github.history(BRANCH)) == 2 and len(github.open_pulls()) == 1


def test_a_commit_that_was_pushed_and_not_recorded_is_confirmed_and_not_made_again(
        workflow, begun, github, look, dies):
    dies(delivery, "_acknowledge", lambda: send(begun, first_group()))
    assert the_run(workflow).publishing is not None
    head = head_of(github)
    look(GONE)
    run = the_run(workflow)
    assert stopped_at(workflow) == ("implement", "interrupted")
    assert head_of(github) == head == run.branch["recorded_head"] and len(github.history(BRANCH)) == 1
    assert run.publishing is None and [commit["task_ids"] for commit in run.commits] == [["T001"]]


@pytest.mark.parametrize("cut_off", ["_acknowledge", "_complete"])
def test_work_that_was_all_published_gets_its_pull_request_and_no_new_attempt(
        workflow, begun, github, look, dies, cut_off):
    send(begun, first_group())
    last = dict(second_group(), status="validated_complete")
    dies(delivery, cut_off, lambda: send(begun, last))
    assert github.open_pulls() == []
    look(GONE)
    run = the_run(workflow)
    assert run.state == WATCHING and len(github.open_pulls()) == 1
    assert len(github.history(BRANCH)) == 2 and len(begun.launched) == 1
    look()
    assert the_run(workflow).state == READY and len(github.open_pulls()) == 1


def test_a_dead_attempt_can_report_nothing_once_it_was_taken_over(workflow, begun, github, look):
    begun.dead = True
    look(GONE)
    writes = github.writes()
    assert send(begun, first_group())[0] == {"error": "finished"}
    assert github.writes() == writes


def test_github_out_of_reach_leaves_what_was_left_for_the_next_look(workflow, begun, github, look, dies):
    dies(delivery, "_acknowledge", lambda: send(begun, first_group()))
    github.fail("GET /repos/", status=503)
    look(GONE)
    assert the_run(workflow).state == IMPLEMENTING and the_run(workflow).publishing is not None
    look(600)
    assert stopped_at(workflow) == ("implement", "interrupted") and len(the_run(workflow).commits) == 1


# --- corrections -----------------------------------------------------------------------


@pytest.fixture
def correcting(workflow, opened, github, look):
    """A run whose required check failed, with the attempt at correcting it under way."""
    github.require("build")
    github.check(head_of(github), "build", "failure")
    look()
    assert len(opened.launched) == 2 and taken(opened.invoke())
    return opened


def test_a_correction_that_is_gone_is_given_up_and_the_run_goes_on(workflow, correcting, github, look):
    look()
    assert the_run(workflow).job["finished"] is False  # it is alive, and left alone
    correcting.dead = True
    look(GONE)
    look()
    run = the_run(workflow)
    assert run.state == WATCHING and run.watch["attempts"]["build"]["failure"] == {
        "step": "implement", "reason": "interrupted"}
    assert len(correcting.launched) == 2 and len(marks(github, workflow, journals.BLOCKER)) == 1


@pytest.mark.parametrize("module, cut_off", [(delivery, "_acknowledge"), (delivery, "_complete"),
                                             (watch, "corrected")])
def test_a_correction_that_was_published_counts_wherever_it_was_cut_off(
        workflow, correcting, github, look, dies, module, cut_off):
    dies(module, cut_off, lambda: send(correcting, correction()))
    corrected = head_of(github)
    look(GONE)
    run = the_run(workflow)
    assert run.watch["attempts"]["build"]["corrective_head"] == corrected == run.branch["recorded_head"]
    assert run.watch["attempts"]["build"]["failure"] is None and len(correcting.launched) == 2
    github.check(corrected, "build", "success")
    look()
    assert the_run(workflow).state == READY
