"""Telling the requester in Slack that their pull request is ready for review, and when it no longer is.

"Slack notice delivery semantics" in specs/006-agentcore-direct-implementation/contracts/direct-implementation.md:
the same pull request as on the issue, where the request was made, one post
for each attempt, another attempt only after a certain failure, and nothing
done on GitHub or by the skill because of a message.
"""

import pytest

from common.spec_implementation import BLOCKED, CLOSED, READY, dispatch
from common.spec_implementation import journal as journals
from common.spec_implementation.notices import (DELIVERED, EXHAUSTED, PENDING, SENDING, SUPERSEDED, UNCERTAIN,
                                                UNDELIVERED, Outcome)
from conftest import ISSUE, head_of, marks, restarted, the_run

WHERE = {"kind": "slack", "channel": "C1", "thread": "111.222"}
LOST = Outcome(UNDELIVERED, "not_reached")
UNKNOWN = Outcome(UNCERTAIN, "no_answer")


class Slack:
    """Where the notices go. What becomes of the next ones of a kind is said beforehand; the rest arrive."""

    def __init__(self):
        self.sent = []
        self.to_come = {}
        self.before = None  # called before an answer, with what is being sent

    def will(self, code, *outcomes):
        self.to_come.setdefault(code, []).extend(outcomes)

    def __call__(self, to, code, detail):
        self.sent.append((to, code, detail))
        if self.before:
            self.before(code)
        waiting = self.to_come.get(code)
        return waiting.pop(0) if waiting else Outcome(DELIVERED, receipt={"channel": "C1", "ts": f"{len(self.sent)}.1"})

    def of(self, *codes):
        """The codes of what was sent, those named only, in order."""
        return [code for _, code, _ in self.sent if code in codes]


@pytest.fixture
def slack(workflow):
    workflow.notify = Slack()
    return workflow.notify


def kept(workflow, kind="ready"):
    return [held for held in the_run(workflow).notices if held["kind"] == kind]


def made(github, workflow):
    """Everything there is on GitHub and every attempt that was started: what a message must never change."""
    return (dict(github.branches), len(github.open_pulls()), [c["body"] for c in github.issue_comments(ISSUE)],
            list(workflow.runner.launched))


def close(github, merged=False):
    """A person closes or merges the run's pull request."""
    [pull] = github.open_pulls()
    pull.update(state="closed", merged=merged)


def passing(github, check="build"):
    github.require(check)
    github.check(head_of(github), check, "success")


# --- ready --------------------------------------------------------------------------------


def test_the_notice_and_the_issue_name_the_same_pull_request_and_the_notice_goes_where_it_was_asked(
        workflow, slack, opened, github, look):
    passing(github)
    look()
    [(to, _, detail)] = [sent for sent in slack.sent if sent[1] == "ready"]
    [on_issue] = marks(github, workflow, journals.READY)
    assert to == WHERE and detail["pull"] == the_run(workflow).pr["url"] and detail["pull"] in on_issue["body"]
    from common.spec_implementation import wording
    said = wording.notice("ready", detail)
    assert detail["pull"] in said and detail["spec"] in said
    assert "ready for review" in said and "not merged" in said

    [held] = kept(workflow)
    assert held["state"] == DELIVERED and held["receipt"]["ts"] and held["step"] in the_run(workflow).milestones


def test_one_that_did_not_arrive_is_tried_twice_more_and_nothing_else_is_done(workflow, slack, opened, github, look):
    passing(github)
    slack.will("ready", LOST, LOST, LOST, LOST)
    look()
    before = made(github, workflow)
    assert len(before[2]) == 3 and kept(workflow)[0]["state"] == UNDELIVERED
    for _ in range(8):
        look()
    [held] = kept(workflow)
    assert (held["state"], held["attempts"]) == (EXHAUSTED, 3) and slack.of("ready") == ["ready"] * 3
    assert made(github, workflow) == before and the_run(workflow).state == READY


def test_a_retry_comes_no_sooner_than_slack_asked(workflow, slack, opened, github, look, clock):
    passing(github)
    slack.will("ready", Outcome(UNDELIVERED, "rate_limited", retry_after=1000))
    look()
    for _ in range(3):
        look()
    assert slack.of("ready") == ["ready"]
    look()
    assert slack.of("ready") == ["ready"] * 2 and kept(workflow)[0]["state"] == DELIVERED


def test_the_run_is_due_when_the_retry_is(workflow, slack, opened, github, look, clock):
    passing(github)
    slack.will("ready", LOST)
    look()
    run = the_run(workflow)
    assert run.due_at == kept(workflow)[0]["due_at"] == clock() + 60


def test_one_that_may_have_arrived_is_never_sent_again(workflow, slack, opened, github, look):
    passing(github)
    slack.will("ready", UNKNOWN)
    for _ in range(5):
        look()
    assert slack.of("ready") == ["ready"] and kept(workflow)[0]["state"] == UNCERTAIN
    assert the_run(workflow).state == READY  # GitHub says so, whatever Slack does


def test_a_worker_that_dies_while_sending_leaves_it_uncertain(workflow, slack, opened, github, look):
    class Gone(BaseException):
        pass

    def die(code):
        if code == "ready":
            assert kept(workflow)[0]["state"] == SENDING
            raise Gone()
    passing(github)
    slack.before = die
    with pytest.raises(Gone):
        look()
    slack.before = None
    again = restarted(workflow)
    for _ in range(4):
        workflow.clock.advance(400)
        dispatch.tick(again)
    [held] = kept(workflow)
    assert (held["state"], held["reason"]) == (UNCERTAIN, "interrupted") and slack.of("ready") == ["ready"]


def test_a_worker_that_dies_before_sending_leaves_it_to_the_next(workflow, slack, opened, github, look, monkeypatch):
    from common.spec_implementation import notices
    send, broken = notices.send, []

    def once(*given):
        if not broken:
            broken.append(True)
            raise RuntimeError()
        return send(*given)
    monkeypatch.setattr(notices, "send", once)
    passing(github)
    look()
    assert kept(workflow)[0]["state"] == PENDING and len(marks(github, workflow, journals.READY)) == 1
    look()
    assert kept(workflow)[0]["state"] == DELIVERED and slack.of("ready") == ["ready"]
    assert len(marks(github, workflow, journals.READY)) == 1


# --- a ready that no longer holds ---------------------------------------------------------


def test_a_retry_waits_while_a_check_runs_again(workflow, slack, opened, github, look):
    passing(github)
    slack.will("ready", LOST)
    look()
    github.check(head_of(github), "build", None)  # someone runs it again
    look()
    look()
    assert slack.of("ready") == ["ready"] and the_run(workflow).due_at > workflow.clock()
    github.check(head_of(github), "build", "success")
    look()
    assert slack.of("ready") == ["ready"] * 2 and kept(workflow)[0]["state"] == DELIVERED


@pytest.mark.parametrize("merged", [True, False])
def test_a_retry_is_given_up_when_the_pull_request_was_closed(workflow, slack, opened, github, look, merged):
    passing(github)
    slack.will("ready", LOST)
    look()
    close(github, merged)
    look()
    look()
    assert the_run(workflow).state == CLOSED and kept(workflow)[0]["state"] == SUPERSEDED
    assert slack.of("ready") == ["ready"]


def test_a_retry_is_given_up_when_someone_else_pushed(workflow, slack, opened, github, look):
    passing(github)
    slack.will("ready", LOST)
    look()
    github.push(the_run(workflow).branch["name"], {"src/cart.py": "TOTAL = 9\n"}, message="theirs")
    look()
    look()
    assert the_run(workflow).state == BLOCKED and kept(workflow)[0]["state"] == SUPERSEDED
    assert slack.of("ready") == ["ready"]


def test_github_is_asked_again_right_before_it_is_sent(workflow, slack, opened, github, look, monkeypatch):
    from common.spec_implementation import pull_requests
    passing(github)
    report = pull_requests.report

    def closed_meanwhile(flow, run, hub, kind, *more):
        done = report(flow, run, hub, kind, *more)
        if kind == journals.READY:
            close(github)
        return done
    monkeypatch.setattr(pull_requests, "report", closed_meanwhile)
    look()
    assert slack.of("ready") == []
    look()
    assert the_run(workflow).state == CLOSED and slack.of("ready", "closed") == ["closed"]
