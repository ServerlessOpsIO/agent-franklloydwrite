"""What is kept of each `started`, `ready` and `withdrawn` notice, and when one may be sent.

"Slack transition notice" in specs/006-agentcore-direct-implementation/data-model.md.
"""

import json

import pytest

from common.spec_implementation import WATCHING, notices, state
from common.spec_implementation.notices import (DELIVERED, EXHAUSTED, KEPT, MOST_ATTEMPTS, PENDING, READY, SENDING,
                                                STARTED, SUPERSEDED, UNCERTAIN, UNDELIVERED, WAITS, WITHDRAWN, Outcome)
from conftest import SPEC_DIR

OLD, NEW = "a" * 40, "b" * 40
PULL = "https://github.com/acme/shop/pull/7"


@pytest.fixture
def run(workflow):
    held = state.Run(1001, SPEC_DIR, repository="acme/shop", state=WATCHING, requester_principal="slack:T1:U1",
                     reply_context={"kind": "slack", "channel": "C1", "thread": "1.2"},
                     pr={"number": 7, "url": PULL})
    return workflow.store.create(held)


def ready(run, workflow, head=OLD, step="ready_for_review"):
    return notices.record(run, READY, step, head, workflow.clock())


def withdrawn(run, workflow, head=NEW):
    return notices.record(run, WITHDRAWN, f"readiness_pending:{head}", head, workflow.clock())


def answers(workflow, *outcomes):
    """Have the messages come to these ends, in turn. Return what was sent, and as what it was stored just then."""
    seen, left = [], list(outcomes)

    def notify(to, code, detail):
        stored = workflow.store.load(1001, SPEC_DIR)
        seen.append((to, code, detail, [held["state"] for held in stored.notices]))
        made = left.pop(0)
        if isinstance(made, Exception):
            raise made
        return made
    workflow.notify = notify
    return seen


def test_a_notice_names_its_run_its_pull_request_the_commit_the_milestone_and_who_asked(run, workflow):
    held = ready(run, workflow)
    assert held["id"] == "ready:1:ready_for_review" and held["state"] == PENDING and held["attempts"] == 0
    assert (held["run_id"], held["generation"], held["pull"], held["url"]) == (run.run_id, 1, 7, PULL)
    assert (held["head"], held["step"]) == (OLD, "ready_for_review")
    assert (held["to"], held["requester"]) == (run.reply_context, "slack:T1:U1")
    assert held["due_at"] == workflow.clock()


def test_the_same_step_is_one_notice_however_often_it_is_recorded(run, workflow):
    first = ready(run, workflow)
    first["state"] = DELIVERED
    assert ready(run, workflow) is first and len(run.notices) == 1


def test_it_is_stored_as_being_sent_before_it_is_and_with_its_receipt_after(run, workflow):
    receipt = {"channel": "C1", "ts": "9.9"}
    seen = answers(workflow, Outcome(DELIVERED, receipt=receipt))
    run.reply_context = {"kind": "slack", "channel": "C9", "thread": "9.9"}
    held = ready(run, workflow)
    run.reply_context = {}  # where the notice goes was settled when it was made
    notices.send(workflow, run, held)

    [(to, code, detail, stored)] = seen
    assert to == {"kind": "slack", "channel": "C9", "thread": "9.9"} and code == "ready" and detail["pull"] == PULL
    assert stored == [SENDING]
    [kept] = workflow.store.again(run).notices
    assert (kept["state"], kept["attempts"], kept["receipt"], kept["due_at"]) == (DELIVERED, 1, receipt, None)


def test_only_what_certainly_did_not_arrive_is_tried_again_and_only_twice(run, workflow, clock):
    answers(workflow, *[Outcome(UNDELIVERED, "not_reached")] * MOST_ATTEMPTS)
    held = ready(run, workflow)
    for wait in WAITS:
        notices.send(workflow, run, held)
        assert held["state"] == UNDELIVERED and held["due_at"] == clock() + wait == notices.next_at(run, clock())
        assert notices.due(run, READY, clock()) is None
        clock.advance(wait)
        assert notices.due(run, READY, clock()) is held
    notices.send(workflow, run, held)
    assert (held["state"], held["attempts"], held["reason"]) == (EXHAUSTED, 3, "not_reached")
    clock.advance(10 ** 6)
    assert notices.due(run, READY, clock()) is None and notices.next_at(run, 0) is None


@pytest.mark.parametrize("asked, waited", [(3600, 3600), (5, WAITS[0]), (None, WAITS[0])])
def test_it_waits_as_long_as_the_other_side_asked_and_never_less_than_its_own_wait(run, workflow, clock, asked, waited):
    answers(workflow, Outcome(UNDELIVERED, "rate_limited", retry_after=asked))
    held = ready(run, workflow)
    notices.send(workflow, run, held)
    assert held["due_at"] == clock() + waited


@pytest.mark.parametrize("came_to", [Outcome(UNCERTAIN, "no_answer"), RuntimeError("what it said")])
def test_a_message_that_may_have_arrived_is_not_sent_again(run, workflow, clock, came_to):
    seen = answers(workflow, came_to)
    held = ready(run, workflow)
    notices.send(workflow, run, held)
    clock.advance(10 ** 6)
    assert held["state"] == UNCERTAIN and notices.due(run, READY, clock()) is None and len(seen) == 1
    assert "what it said" not in json.dumps(workflow.store.again(run).to_item())


def test_an_attempt_whose_worker_is_gone_is_uncertain(run, workflow, clock):
    held = ready(run, workflow)
    held.update(state=SENDING, attempts=1, due_at=None)
    notices.abandoned(run)
    assert (held["state"], held["reason"]) == (UNCERTAIN, "interrupted")
    assert notices.due(run, READY, clock()) is None


def test_nothing_is_sent_by_a_worker_that_lost_the_run(run, workflow):
    seen = answers(workflow)
    held = ready(run, workflow)
    workflow.store.save(workflow.store.again(run))  # someone else changed it
    with pytest.raises(state.Conflict):
        notices.send(workflow, run, held)
    assert seen == []


def test_a_withdrawal_takes_the_place_of_a_ready_that_was_not_sent(run, workflow, clock):
    obsolete = ready(run, workflow)
    held = withdrawn(run, workflow)
    assert obsolete["state"] == SUPERSEDED and notices.due(run, READY, clock()) is None
    assert notices.due(run, WITHDRAWN, clock()) is held


def test_a_second_withdrawal_takes_the_place_of_a_first_that_was_not_sent(run, workflow, clock):
    first, second = withdrawn(run, workflow, OLD), withdrawn(run, workflow, NEW)
    assert first["state"] == SUPERSEDED and notices.due(run, WITHDRAWN, clock()) is second


@pytest.mark.parametrize("settled", [DELIVERED, UNCERTAIN, EXHAUSTED])
def test_what_was_sent_stays_as_it_ended(run, workflow, settled):
    old = ready(run, workflow)
    old["state"] = settled
    withdrawn(run, workflow)
    assert old["state"] == settled


def test_no_ready_is_sent_while_a_withdrawal_is_still_to_be_settled(run, workflow, clock):
    answers(workflow, Outcome(UNDELIVERED, "not_reached"), Outcome(UNCERTAIN, "no_answer"))
    first = withdrawn(run, workflow)
    again = ready(run, workflow, NEW, f"ready_for_review:{NEW}")
    assert first["state"] == PENDING and notices.due(run, READY, clock()) is None

    notices.send(workflow, run, first)
    assert notices.due(run, READY, clock()) is None  # it waits for its second attempt
    clock.advance(WAITS[0])
    notices.send(workflow, run, first)
    assert notices.due(run, READY, clock()) is again


def test_a_run_keeps_a_bounded_number_of_them_and_never_drops_one_that_may_still_be_sent(run, workflow):
    waiting = withdrawn(run, workflow, "0" * 40)
    for number in range(2 * KEPT):
        ready(run, workflow, NEW, f"ready_for_review:{number}")["state"] = DELIVERED
    assert len(run.notices) == KEPT and waiting in run.notices


def test_a_line_in_the_log_says_which_and_how_it_ended_and_not_what_was_said_or_where(run, workflow, monkeypatch):
    from common.spec_implementation import logs
    lines = []
    monkeypatch.setattr(logs, "_sink", lambda event, facts: lines.append((event, facts)))
    answers(workflow, Outcome(UNDELIVERED, "channel_not_found"))
    notices.send(workflow, run, ready(run, workflow))
    [(event, facts)] = lines
    assert event == "notice" and facts["kind"] == "ready" and facts["outcome"] == UNDELIVERED
    assert facts["reason"] == "channel_not_found" and facts["attempts"] == 1
    assert "C1" not in json.dumps(facts) and PULL not in json.dumps(facts)


def test_a_withdrawal_links_the_pull_request_and_says_what_is_waited_for():
    from common.spec_implementation import wording
    said = wording.notice("withdrawn", {"spec": "acme/shop: specs/001", "pull": PULL})
    assert PULL in said and "not ready for review" in said and "withdrawn" in said and "verified" in said


# --- the start (spec 007) -------------------------------------------------------------


@pytest.fixture
def new(workflow):
    """A run at its very start: there is no pull request, and no commit."""
    return workflow.store.create(state.Run(
        1001, SPEC_DIR, repository="acme/shop", state="queued", requester_principal="slack:T1:U1",
        reply_context={"kind": "slack", "channel": "C1", "thread": "1.2"}))


def started(run, workflow):
    return notices.record(run, STARTED, "start", None, workflow.clock(), issue=7)


def test_a_start_is_kept_without_a_pull_request_once_for_each_generation(new, workflow):
    held = started(new, workflow)
    assert (held["id"], held["state"], held["attempts"]) == ("started:1:start", PENDING, 0)
    assert (held["pull"], held["url"], held["head"]) == (None, None, None) and held["to"] == new.reply_context
    held["state"] = DELIVERED
    assert started(new, workflow) is held and len(new.notices) == 1
    new.generation = 2
    assert started(new, workflow)["id"] == "started:2:start"


def test_a_start_goes_where_the_work_was_asked_for_and_is_tried_no_more_than_the_others(new, workflow, clock):
    seen = answers(workflow, *[Outcome(UNDELIVERED, "not_reached")] * MOST_ATTEMPTS)
    held = started(new, workflow)
    notices.tell(workflow, new, STARTED)
    notices.tell(workflow, new, STARTED)  # not due again yet
    assert len(seen) == 1 and seen[0][3] == [SENDING]
    for wait in WAITS:
        clock.advance(wait)
        notices.tell(workflow, new, STARTED)
    clock.advance(10 ** 6)
    notices.tell(workflow, new, STARTED)
    assert (held["state"], held["attempts"], len(seen)) == (EXHAUSTED, 3, 3)
    assert all(to == {"kind": "slack", "channel": "C1", "thread": "1.2"} for to, *_ in seen)


def test_a_start_that_was_not_sent_is_given_up_once_there_is_newer_news(run, workflow):
    held = started(run, workflow)
    ready(run, workflow)
    assert held["state"] == SUPERSEDED and held["due_at"] is None


def test_an_interrupted_start_is_uncertain_and_is_not_sent_again(new, workflow, clock):
    held = started(new, workflow)
    held["state"] = SENDING
    notices.abandoned(new)
    notices.tell(workflow, new, STARTED)
    assert (held["state"], held["reason"]) == (UNCERTAIN, "interrupted")


def test_a_start_says_what_the_issue_says_and_not_that_the_command_runs():
    from common.spec_implementation import wording
    said = wording.notice("started", {"spec": "acme/shop:specs/x", "branch": "feature/x", "issue": 7})
    assert "acme/shop:specs/x" in said and "#7" in said and "`feature/x`" in said and "has started" in said
    for never in ("running", "speckit", "ready", "complete", "None"):
        assert never not in said
