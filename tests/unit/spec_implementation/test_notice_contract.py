"""Telling the requester in Slack that their pull request is ready for review, and when it no longer is.

"Slack notice delivery semantics" in specs/006-agentcore-direct-implementation/contracts/direct-implementation.md:
the same pull request as on the issue, where the request was made, one post
for each attempt, another attempt only after a certain failure, and nothing
done on GitHub or by the skill because of a message.
"""

import pytest

from common.spec_implementation import BLOCKED, CLOSED, IMPLEMENTING, PAUSED, QUEUED, READY, WATCHING, dispatch
from common.spec_implementation import notices as ledger
from common.spec_implementation import journal as journals
from common.spec_implementation.notices import (DELIVERED, EXHAUSTED, PENDING, SENDING, SUPERSEDED, UNCERTAIN,
                                                UNDELIVERED, Outcome)
from conftest import (ISSUE, ISSUE_REQUEST, RESUME, REVIEWER, SLUG, blocked, complete, correct, first_group, head_of,
                      kinds, marks, restarted, second_group, send, taken, the_run)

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


# --- a correction withdraws it ------------------------------------------------------------


@pytest.fixture
def ask(github, opened, look):
    """Have a reviewer, who is not the requester, ask for a correction, and the command be started for it."""
    def asked():
        [pull] = github.open_pulls()
        if REVIEWER not in pull["reviewers"]:
            pull["reviewers"].append(dict(REVIEWER))
        github.add_comment(pull["number"], "@implementer please add a regression test", REVIEWER, "issue")
        look()
    return asked


def test_a_correction_withdraws_readiness_and_a_new_pass_renews_it_for_the_same_pull_request(
        workflow, slack, opened, github, look, ask):
    passing(github)
    look()
    first = head_of(github)
    ask()
    correct(workflow.runner)
    look()
    assert slack.of("ready", "withdrawn") == ["ready", "withdrawn"] and the_run(workflow).state == WATCHING
    look()
    assert slack.of("ready") == ["ready"]  # the new head's check has not reported
    github.check(head_of(github), "build", "success")
    look()
    look()
    assert slack.of("ready", "withdrawn") == ["ready", "withdrawn", "ready"]
    told = [(to, detail["pull"]) for to, code, detail in slack.sent if code in ("ready", "withdrawn")]
    assert told == [(WHERE, the_run(workflow).pr["url"])] * 3  # the requester, not the reviewer
    old, new = kept(workflow)
    [withdrawal] = kept(workflow, "withdrawn")
    assert old["head"] == first != new["head"] == withdrawal["head"] == head_of(github)
    assert len({old["id"], new["id"], withdrawal["id"]}) == 3


@pytest.mark.parametrize("first, ended", [
    ([LOST], SUPERSEDED), ([LOST] * 3, EXHAUSTED), ([UNKNOWN], UNCERTAIN)])
def test_it_is_withdrawn_whatever_became_of_the_first_ready_notice(workflow, slack, opened, github, look, ask,
                                                                   first, ended):
    passing(github)
    slack.will("ready", *first)
    look()
    if ended == EXHAUSTED:
        look()
        look()
        look()
    elif ended == SUPERSEDED:
        # It waits for its second attempt, which Slack asked to be a long time off.
        run = the_run(workflow)
        run.notices[0]["due_at"] = workflow.clock() + 10 ** 6
        workflow.store.save(run)
    before = len(slack.of("ready"))
    ask()
    correct(workflow.runner)
    for _ in range(3):
        look()
    assert kept(workflow)[0]["state"] == ended and len(slack.of("ready")) == before
    assert slack.of("withdrawn") == ["withdrawn"]


def test_it_is_withdrawn_when_the_first_ready_notice_was_never_even_tried(workflow, slack, opened, github, look, ask,
                                                                          monkeypatch):
    from common.spec_implementation import watch
    passing(github)
    monkeypatch.setattr(watch, "_holds", lambda *_: False)
    look()
    assert kept(workflow)[0]["state"] == PENDING and slack.of("ready") == []
    ask()
    correct(workflow.runner)
    monkeypatch.undo()
    look()
    assert kept(workflow)[0]["state"] == SUPERSEDED and slack.of("ready", "withdrawn") == ["withdrawn"]


def test_a_withdrawal_that_did_not_arrive_is_settled_before_ready_is_said_again(workflow, slack, opened, github, look,
                                                                               ask):
    passing(github)
    look()
    ask()
    correct(workflow.runner)
    github.check(head_of(github), "build", "success")
    slack.will("withdrawn", LOST, LOST, LOST)
    look()
    # The issue calls it ready again already. In Slack the withdrawal still goes first.
    assert the_run(workflow).state == READY and slack.of("ready", "withdrawn") == ["ready", "withdrawn"]
    for _ in range(6):
        look()
    assert slack.of("ready", "withdrawn") == ["ready", "withdrawn", "withdrawn", "withdrawn", "ready"]
    assert kept(workflow, "withdrawn")[0]["state"] == EXHAUSTED


def test_a_withdrawal_that_may_have_arrived_is_not_sent_again_and_holds_nothing_up(workflow, slack, opened, github,
                                                                                  look, ask):
    passing(github)
    look()
    ask()
    correct(workflow.runner)
    github.check(head_of(github), "build", "success")
    slack.will("withdrawn", UNKNOWN)
    for _ in range(3):
        look()
    assert slack.of("ready", "withdrawn") == ["ready", "withdrawn", "ready"]
    assert kept(workflow, "withdrawn")[0]["state"] == UNCERTAIN


@pytest.mark.parametrize("ends", [PAUSED, BLOCKED])
def test_a_withdrawal_is_still_retried_when_the_run_pauses_or_stops_and_nothing_else_is_done(
        workflow, slack, opened, github, look, ask, ends):
    passing(github)
    look()
    ask()
    correct(workflow.runner)
    slack.will("withdrawn", Outcome(UNDELIVERED, "rate_limited", retry_after=7 * 60 * 60), LOST)
    look()  # the new head's check has not reported
    if ends == BLOCKED:
        github.push(the_run(workflow).branch["name"], {"src/cart.py": "TOTAL = 9\n"}, message="theirs")
        look()
    else:
        look(6 * 60 * 60 + 1)
    run, before, asked = the_run(workflow), made(github, workflow), len(github.calls)
    assert run.state == ends and run.due_at == kept(workflow, "withdrawn")[0]["due_at"]
    assert slack.of("withdrawn") == ["withdrawn"]

    look(7 * 60 * 60)
    look()
    look()
    [held] = kept(workflow, "withdrawn")
    assert (held["state"], held["attempts"]) == (DELIVERED, 3) and slack.of("ready") == ["ready"]
    run = the_run(workflow)
    assert run.state == ends and run.due_at is None
    assert made(github, workflow) == before and len(github.calls) == asked


def test_a_correction_before_anything_was_ready_withdraws_nothing(workflow, slack, opened, github, look):
    github.require("build")
    github.check(head_of(github), "build", "failure")
    look()
    correct(workflow.runner)
    github.check(head_of(github), "build", "success")
    look()
    assert slack.of("ready", "withdrawn") == ["ready"] and marks(github, workflow, journals.READINESS_PENDING) == []


def test_a_second_correction_before_it_is_ready_again_withdraws_nothing_more(workflow, slack, opened, github, look,
                                                                            ask):
    passing(github)
    look()
    for _ in range(2):
        ask()
        correct(workflow.runner)
        look()
    assert slack.of("ready", "withdrawn") == ["ready", "withdrawn"]


@pytest.mark.parametrize("outcome", ["refused", "no_change", "same_content", "taken_back"])
def test_a_correction_that_was_not_published_withdraws_nothing(workflow, slack, opened, github, look, ask, outcome):
    passing(github)
    look()
    ask()
    before = head_of(github)
    if outcome == "taken_back":
        [comment] = [c for c in github.comments.values() if c["user"]["login"] == REVIEWER["login"]]
        github.edit_comment(comment["id"], "never mind")
        look()
    else:
        assert taken(workflow.runner.invoke())
        as_it_is = github.commits[before]["files"]["src/cart.py"]
        send(workflow.runner, {"refused": blocked("validate", "tests_failed"), "no_change": complete(changes={}),
                               "same_content": complete(changes={"src/cart.py": as_it_is})}[outcome])
    for _ in range(3):
        look()
    assert head_of(github) == before and the_run(workflow).state == READY
    assert slack.of("ready", "withdrawn") == ["ready"] and kept(workflow, "withdrawn") == []
    assert kinds(github, workflow) == [journals.START, journals.PR_OPENED, journals.READY]


def test_a_correction_whose_worker_dies_right_after_it_still_withdraws(workflow, slack, opened, github, look, ask,
                                                                       monkeypatch):
    from common.spec_implementation import pull_requests
    passing(github)
    look()
    ask()
    report = pull_requests.report

    def die(*given):
        if given[3] == journals.READINESS_PENDING:
            raise KeyboardInterrupt()
        return report(*given)
    monkeypatch.setattr(pull_requests, "report", die)
    with pytest.raises(KeyboardInterrupt):
        correct(workflow.runner)
    monkeypatch.undo()
    assert marks(github, workflow, journals.READINESS_PENDING) == []
    look()
    look()
    assert len(marks(github, workflow, journals.READINESS_PENDING)) == 1
    assert slack.of("ready", "withdrawn") == ["ready", "withdrawn"]


# --- the issue says ready, and the worker is gone before the run does -----------------------


class Cut(BaseException):
    """The worker is gone, at this very point."""


@pytest.fixture
def said_ready(workflow, slack, opened, github, look, monkeypatch):
    """The issue has just been told that the pull request is ready, and nothing of that was written down."""
    passing(github)
    put = workflow.store.put_intent

    def cut(run, intent, new=False):
        if intent["logical_step"].startswith(journals.READY) and intent["state"] == journals.CONFIRMED:
            raise Cut()
        return put(run, intent, new=new)
    monkeypatch.setattr(workflow.store, "put_intent", cut)
    with pytest.raises(Cut):
        look()
    monkeypatch.undo()
    workflow.clock.advance(301)  # until the worker's lease has run out
    assert len(marks(github, workflow, journals.READY)) == 1 and kept(workflow) == []


def test_the_notice_is_made_from_what_the_issue_says(workflow, slack, github, look, said_ready):
    look()
    look()
    assert slack.of("ready") == ["ready"] and len(marks(github, workflow, journals.READY)) == 1
    assert kept(workflow)[0]["head"] == head_of(github)


def test_a_correction_that_comes_first_withdraws_what_the_issue_says(workflow, slack, github, look, said_ready, ask):
    ask()  # the next look finds a request to carry out
    correct(workflow.runner)
    look()
    assert slack.of("ready", "withdrawn") == ["withdrawn"] and kept(workflow)[0]["state"] == SUPERSEDED
    assert kinds(github, workflow)[-2:] == [journals.READY, journals.READINESS_PENDING]
    github.check(head_of(github), "build", "success")
    look()
    assert slack.of("ready", "withdrawn") == ["withdrawn", "ready"]
    assert len(marks(github, workflow, journals.READY)) == 2


def test_it_is_withdrawn_later_when_the_issue_cannot_be_read_until_after_the_correction(
        workflow, slack, github, look, said_ready, ask, monkeypatch):
    from common.spec_implementation.github import Unavailable
    find = workflow.journal.find_comment

    def unreadable(hub, number, mark):
        if f":{journals.READY}" in mark:
            raise Unavailable("unavailable")
        return find(hub, number, mark)
    monkeypatch.setattr(workflow.journal, "find_comment", unreadable)
    ask()
    correct(workflow.runner)
    assert kept(workflow, "withdrawn") == []  # whether there is anything to withdraw is not known yet
    monkeypatch.undo()
    look()
    assert slack.of("ready", "withdrawn") == ["withdrawn"]
    assert kinds(github, workflow)[-2:] == [journals.READY, journals.READINESS_PENDING]


def test_what_the_issue_said_of_an_old_head_is_never_taken_for_the_new_one(workflow, slack, github, look, said_ready,
                                                                          ask, monkeypatch):
    from common.spec_implementation.github import Unavailable
    find = workflow.journal.find_comment

    def unreadable(hub, number, mark):
        if f":{journals.READY}" in mark:
            raise Unavailable("unavailable")
        return find(hub, number, mark)
    monkeypatch.setattr(workflow.journal, "find_comment", unreadable)
    ask()
    correct(workflow.runner)
    github.check(head_of(github), "build", "success")
    look()  # the new head has passed, and what the issue says of the old one still cannot be read
    assert the_run(workflow).state == WATCHING and slack.of("ready", "withdrawn") == []

    monkeypatch.undo()
    look()
    look()
    assert slack.of("ready", "withdrawn") == ["withdrawn", "ready"]
    assert kinds(github, workflow)[-3:] == [journals.READY, journals.READINESS_PENDING, journals.READY]


def test_a_ready_comment_that_was_never_posted_withdraws_nothing(workflow, slack, opened, github, look, ask,
                                                                 monkeypatch):
    passing(github)
    monkeypatch.setattr(workflow.store, "holds", lambda run: (_ for _ in ()).throw(Cut()))
    with pytest.raises(Cut):
        look()  # it was about to be posted
    monkeypatch.undo()
    workflow.clock.advance(301)
    ask()
    correct(workflow.runner)
    look()
    assert slack.of("ready", "withdrawn") == [] and marks(github, workflow, journals.READINESS_PENDING) == []


# --- the start (spec 007) -------------------------------------------------------------------


class Gone(BaseException):
    """The machine is gone, wherever it was."""


@pytest.fixture
def order(workflow, slack, github, monkeypatch):
    """What happened at a start, in the order it did."""
    seen, launch, post = [], workflow.runner.start, github.add_comment
    slack.before = lambda code: seen.append(f"slack:{code}")

    def start(run, job, archive):
        seen.append("launch")
        return launch(run, job, archive)

    def comment(*given, **more):
        seen.append("issue")
        return post(*given, **more)
    monkeypatch.setattr(workflow.runner, "start", start)
    monkeypatch.setattr(github, "add_comment", comment)
    return seen


def finish(workflow, github, look):
    """Do the rest of the work, as when nothing is the matter."""
    assert taken(workflow.runner.invoke())
    assert taken(send(workflow.runner, first_group(), second_group(), complete())[-1])
    look()
    look()
    assert the_run(workflow).state == READY and len(github.open_pulls()) == 1


def test_a_place_in_the_queue_is_not_a_start(workflow, slack, requester):
    assert workflow.handle(ISSUE_REQUEST, requester).code == "queued"
    assert slack.sent == [] and the_run(workflow).notices == [] and the_run(workflow).milestones == {}


def test_the_issue_has_the_start_before_slack_does_and_both_before_the_work_begins(
        workflow, slack, github, requester, tick, order):
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    assert order == ["issue", "slack:started", "launch"]
    [(to, _, detail)] = slack.sent
    assert to == WHERE and detail["issue"] == ISSUE
    [held] = kept(workflow, "started")
    assert held["state"] == DELIVERED and held["receipt"]["ts"] and held["id"] == "started:1:start"


def test_a_start_the_issue_does_not_have_is_told_nowhere_and_nothing_is_launched(
        workflow, slack, github, requester, tick, order):
    github.fail(on=f"GET /repos/{SLUG}/issues/comments/", status=404)
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    run = the_run(workflow)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("start_comment", "unconfirmed")
    assert order == ["issue", "slack:blocked"] and slack.sent[0][2]["confirmed"] == ["branch"]


def test_a_start_that_cannot_be_read_back_just_now_waits_and_goes_on_later(
        workflow, slack, github, requester, tick, look, order):
    github.fail(on=f"GET /repos/{SLUG}/issues/comments/", status=503)
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    assert the_run(workflow).state == QUEUED and order == ["issue"]
    look()
    assert the_run(workflow).state == IMPLEMENTING and order == ["issue", "slack:started", "launch"]


def test_one_that_did_not_arrive_is_tried_twice_more_while_the_work_goes_on(
        workflow, slack, github, requester, tick, look, clock):
    slack.will("started", LOST, LOST, LOST, LOST)
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    run = the_run(workflow)
    assert run.state == IMPLEMENTING and len(workflow.runner.launched) == 1
    assert run.due_at == kept(workflow, "started")[0]["due_at"] == clock() + 60  # it is due when the retry is
    for _ in range(5):
        look()
    [held] = kept(workflow, "started")
    assert (held["state"], held["attempts"], held["receipt"]) == (EXHAUSTED, 3, None)
    finish(workflow, github, look)
    assert slack.of("started") == ["started"] * 3 and len(workflow.runner.launched) == 1
    assert kinds(github, workflow).count(journals.START) == 1


def test_a_retry_that_arrives_is_the_last(workflow, slack, github, requester, tick, look):
    slack.will("started", LOST)
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    for _ in range(3):
        look()
    assert slack.of("started") == ["started"] * 2 and kept(workflow, "started")[0]["state"] == DELIVERED
    assert slack.sent[1][0] == WHERE and len(workflow.runner.launched) == 1


def test_one_that_may_have_arrived_is_not_sent_again_and_holds_nothing_up(
        workflow, slack, github, requester, tick, look):
    slack.will("started", UNKNOWN)
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    [held] = kept(workflow, "started")
    assert the_run(workflow).state == IMPLEMENTING and (held["state"], held["receipt"]) == (UNCERTAIN, None)
    finish(workflow, github, look)
    assert slack.of("started") == ["started"] and slack.of("ready") == ["ready"]


def test_a_retry_that_is_still_owed_when_the_pull_request_opens_is_made_before_it_is_ready(
        workflow, slack, github, requester, tick, look):
    slack.will("started", LOST)
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    finish(workflow, github, look)
    assert slack.of("started", "pr_opened", "ready") == ["started", "pr_opened", "started", "ready"]


def test_one_that_was_not_sent_is_given_up_when_the_work_stops(workflow, slack, github, requester, tick, look):
    slack.will("started", LOST)
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    workflow.runner.invoke()
    send(workflow.runner, blocked("validate", "tests_failed"))
    for _ in range(3):
        look()
    assert slack.of("started", "blocked") == ["started", "blocked"]
    assert kept(workflow, "started")[0]["state"] == SUPERSEDED and the_run(workflow).due_at is None


@pytest.mark.parametrize("where, sent, ends", [
    ("before it is kept", 1, DELIVERED), ("before it is sent", 1, DELIVERED), ("while it is sent", 1, UNCERTAIN),
    ("before the launch", 1, DELIVERED)])
def test_a_worker_that_dies_at_the_start_repeats_nothing(
        workflow, slack, github, requester, tick, look, monkeypatch, where, sent, ends):
    workflow.handle(ISSUE_REQUEST, requester)

    def die(*_, **__):
        raise Gone()
    with monkeypatch.context() as patched:
        patched.setattr(workflow.store, "release", lambda run: None)
        if where == "before it is kept":
            patched.setattr(ledger, "record", die)
        elif where == "before it is sent":
            patched.setattr(ledger, "send", die)
        elif where == "while it is sent":
            patched.setattr(slack, "before", lambda code: die())
        else:
            from common.spec_implementation import jobs
            patched.setattr(jobs, "issue", die)
        with pytest.raises(Gone):
            tick()
    assert workflow.runner.launched == []
    look()
    assert the_run(workflow).state == IMPLEMENTING and len(workflow.runner.launched) == 1
    assert slack.of("started") == ["started"] * sent and kept(workflow, "started")[0]["state"] == ends
    assert kinds(github, workflow) == [journals.START]


def stop_and_resume(workflow, requester):
    assert workflow.handle(ISSUE_REQUEST, requester).code == "awaiting_consent"
    outcome = workflow.handle(RESUME, requester)
    assert outcome.code == "queued"
    return outcome


def test_going_on_with_the_same_work_is_not_another_start(workflow, slack, github, requester, tick):
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    workflow.runner.invoke()
    send(workflow.runner, blocked("validate", "tests_failed"))
    assert "not on the issue yet" not in stop_and_resume(workflow, requester).text
    tick()
    assert len(workflow.runner.launched) == 2 and slack.of("started") == ["started"]
    assert kinds(github, workflow) == [journals.START]


def test_a_new_generation_is_a_start_of_its_own(workflow, slack, github, requester, tick):
    workflow.runner.cannot = "no_namespaces"  # it stops before anything is made
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    workflow.runner.cannot = None
    assert workflow.handle(ISSUE_REQUEST, requester).code == "queued"
    tick()
    assert the_run(workflow).generation == 2 and slack.of("started", "blocked") == ["blocked", "started"]
    assert [held["id"] for held in kept(workflow, "started")] == ["started:2:start"]


def test_a_run_from_before_there_were_such_notices_is_told_of_no_start_now(workflow, slack, github, requester, tick):
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    workflow.runner.invoke()
    send(workflow.runner, blocked("validate", "tests_failed"))
    run = the_run(workflow)
    run.notices = []
    workflow.store.save(run)
    slack.sent.clear()
    stop_and_resume(workflow, requester)
    tick()
    assert the_run(workflow).state == IMPLEMENTING and slack.sent == [] and kept(workflow, "started") == []


def test_work_that_only_needs_its_pull_request_has_its_start_on_the_issue_first(
        workflow, slack, github, requester, tick, order):
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    workflow.runner.invoke()
    github.fail(on=f"POST /repos/{SLUG}/pulls", status=403)
    send(workflow.runner, first_group(), second_group(), complete())
    run = the_run(workflow)
    assert run.state == BLOCKED and run.completion
    # As if the start had never been confirmed: its comment and all that is known of it are gone.
    github.delete_comment(run.milestones.pop(journals.START))
    run.notices = []
    workflow.store.save(run)
    workflow.store.drop_intent(run, journals.COMMENT, journals.START)
    stop_and_resume(workflow, requester)
    order.clear()
    tick()
    assert order[:4] == ["issue", "slack:started", "issue", "slack:pr_opened"]
    assert kinds(github, workflow) == [journals.START, journals.PR_OPENED]
    assert len(github.open_pulls()) == 1 and len(workflow.runner.launched) == 1
