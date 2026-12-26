"""A write to GitHub is made once, and its outcome is known before anything is built on it."""

import pytest

from common.spec_implementation import Blocked, IMPLEMENTING
from common.spec_implementation import github as transport
from common.spec_implementation import journal as journals
from common.spec_implementation import state
from conftest import BOT, ISSUE, REQUESTER, SLUG, SPEC_DIR

COMMENTS = f"POST /repos/{SLUG}/issues/{ISSUE}/comments"


@pytest.fixture
def store(table, clock):
    return state.Store(table, clock)


@pytest.fixture
def hub(app):
    return transport.GitHub(app, SLUG)


@pytest.fixture
def run(store):
    held = store.create(state.Run(repository_id=1001, spec_dir=SPEC_DIR, repository=SLUG, state=IMPLEMENTING,
                                  issue_number=ISSUE, requester_principal="slack:T1:U1"))
    store.claim(held)
    return held


@pytest.fixture
def journal(store):
    return journals.Journal(store)


def posts(github):
    return [call for call in github.writes() if call[1].endswith(f"/issues/{ISSUE}/comments")]


def test_a_milestone_is_posted_once_however_often_it_is_asked_for(journal, run, hub, github):
    first = journal.comment(run, hub, journals.START, "Implementation has started.")
    again = journal.comment(run, hub, journals.START, "Implementation has started.")
    assert first == again and len(posts(github)) == 1
    [comment] = github.issue_comments(ISSUE)
    assert comment["body"].startswith("Implementation has started.")
    assert journals.marker(run.run_id, journals.START) in comment["body"]
    assert run.milestones == {"start": first}
    assert journal.progress(run) == ([("comment", "start")], [])


def test_the_intent_is_recorded_before_the_write(journal, run, hub, store, github):
    seen = []

    def write():
        seen.append(dict(store.intent(run, "comment", "start")))
        return hub.post_comment(ISSUE, "x")

    journal.perform(run, "comment", "start", write, lambda: None, expected_head="abc", milestone_marker="m")
    assert seen[0]["state"] == journals.PREPARED and seen[0]["remote_id"] is None
    held = store.intent(run, "comment", "start")
    assert held["state"] == journals.CONFIRMED and held["remote_id"] == github.issue_comments(ISSUE)[0]["id"]
    assert (held["run_id"], held["action"], held["logical_step"]) == (run.run_id, "comment", "start")
    assert held["expected_head"] == "abc" and held["milestone_marker"] == "m" and held["expected_pr"] is None


def test_a_write_that_was_accepted_and_whose_answer_was_lost_is_found_not_repeated(journal, run, hub, github):
    github.fail(on=COMMENTS, timeout=True, applied=True)
    made = journal.comment(run, hub, journals.START, "Implementation has started.")
    assert made == github.issue_comments(ISSUE)[0]["id"] and len(posts(github)) == 1


def test_a_write_with_no_answer_and_no_trace_stops_and_is_tried_again_only_after_looking(journal, run, hub, github):
    github.fail(on=COMMENTS, timeout=True)
    with pytest.raises(journals.ReportingFailed) as failed:
        journal.comment(run, hub, journals.START, "Implementation has started.")
    assert failed.value.reason == "unconfirmed" and failed.value.step == "start"
    assert journal.progress(run) == ([], [("comment", "start")])
    assert run.milestones == {}

    # While GitHub cannot say whether it is there, nothing is written.
    github.fail(on=f"GET /repos/{SLUG}/issues/{ISSUE}/comments", status=503)
    before = len(posts(github))
    with pytest.raises(journals.ReportingFailed) as failed:
        journal.comment(run, hub, journals.START, "Implementation has started.")
    assert failed.value.reason == "unreadable" and len(posts(github)) == before

    # Once it can, and it is not there, it is written: one comment in all.
    journal.comment(run, hub, journals.START, "Implementation has started.")
    assert len(github.issue_comments(ISSUE)) == 1


def test_a_begun_write_is_looked_for_before_it_is_made_again(journal, run, hub, store, github):
    # A worker recorded the intent, posted, and stopped before recording the outcome.
    mark = journals.marker(run.run_id, journals.START)
    store.put_intent(run, {"run_id": run.run_id, "action": "comment", "logical_step": "start",
                           "state": journals.PREPARED, "remote_id": None}, new=True)
    posted = github.add_comment(ISSUE, f"Implementation has started.\n\n{mark}", {"login": BOT, "id": 9000})
    assert journal.comment(run, hub, journals.START, "Implementation has started.") == posted["id"]
    assert posts(github) == []


def test_a_mark_in_someone_else_s_comment_is_not_the_app_s_milestone(journal, run, hub, github):
    mark = journals.marker(run.run_id, journals.START)
    github.add_comment(ISSUE, f"I can write this too {mark}", REQUESTER)
    made = journal.comment(run, hub, journals.START, "Implementation has started.")
    assert github.comments[made]["user"]["login"] == BOT


def test_a_refusal_is_not_progress_and_leaves_nothing_to_reconcile(journal, run, hub, github):
    github.fail(on=COMMENTS, status=403)
    with pytest.raises(journals.ReportingFailed) as failed:
        journal.comment(run, hub, journals.START, "Implementation has started.")
    assert failed.value.reason == "refused"
    assert journal.progress(run) == ([], [])
    assert journal.confirmed(run, "comment", "start") is None


def test_a_worker_that_lost_its_lease_writes_nothing(journal, run, hub, store, clock, github):
    clock.advance(state.LEASE_SECONDS + 1)
    with pytest.raises(Blocked) as blocked:
        journal.perform(run, "ref", "1", lambda: hub.post_comment(ISSUE, "x"), lambda: None)
    assert blocked.value.reason == "lease_lost" and github.writes() == []

    # Nor one whose run was taken by another worker since.
    other = store.again(run)
    store.claim(other)
    with pytest.raises(Blocked):
        journal.perform(run, "ref", "2", lambda: hub.post_comment(ISSUE, "x"), lambda: None)
    assert github.writes() == []


def test_two_milestones_of_one_kind_are_told_apart_by_their_commit(journal, run, hub, github):
    one = journal.comment(run, hub, journals.READY, "Ready.", head="a" * 40)
    two = journal.comment(run, hub, journals.READY, "Ready.", head="b" * 40)
    assert one != two and len(github.issue_comments(ISSUE)) == 2
    assert journal.comment(run, hub, journals.READY, "Ready.", head="a" * 40) == one
    assert journals.marker("r1", "ready_for_review", "abc") == "<!-- sdd-implement:r1:ready_for_review:abc -->"


def test_another_run_s_comment_is_not_this_run_s(journal, run, hub, github):
    github.add_comment(ISSUE, f"Started.\n\n{journals.marker('an-earlier-run', journals.START)}",
                       {"login": BOT, "id": 9000})
    journal.comment(run, hub, journals.START, "Implementation has started.")
    assert len(github.issue_comments(ISSUE)) == 2


# --- the start, which work waits for (spec 007) -------------------------------------


def start(journal, run, hub):
    return journal.started(run, hub, "Implementation is starting.")


def test_the_start_counts_once_it_was_read_back_from_the_issue(journal, run, hub, github):
    made = start(journal, run, hub)
    assert run.milestones == {"start": made} and len(posts(github)) == 1
    assert github.asked()[-1] == f"GET /repos/{SLUG}/issues/comments/{made}"
    before = list(github.calls)
    assert start(journal, run, hub) == made and github.calls == before  # known, and not asked about again


def test_a_start_that_cannot_be_read_back_just_now_is_not_yet_one_and_is_not_posted_again(journal, run, hub, github):
    github.fail(on=f"GET /repos/{SLUG}/issues/comments/", status=503)
    with pytest.raises(transport.Unavailable):
        start(journal, run, hub)
    assert run.milestones == {}
    assert start(journal, run, hub) == github.issue_comments(ISSUE)[0]["id"] and len(posts(github)) == 1


def test_a_start_that_is_not_on_the_issue_when_read_back_is_not_one(journal, run, hub, github):
    github.fail(on=f"GET /repos/{SLUG}/issues/comments/", status=404)
    with pytest.raises(journals.ReportingFailed) as failed:
        start(journal, run, hub)
    assert failed.value.reason == "unconfirmed" and run.milestones == {}
    assert journal.progress(run) == ([], [("comment", "start")])  # so nobody is told that it is there
    # It was there after all. It is found, and is not posted twice.
    assert start(journal, run, hub) == github.issue_comments(ISSUE)[0]["id"] and len(posts(github)) == 1


def test_a_start_whose_answer_was_lost_is_found_and_counts(journal, run, hub, github):
    github.fail(on=COMMENTS, timeout=True, applied=True)
    assert start(journal, run, hub) == github.issue_comments(ISSUE)[0]["id"] and len(posts(github)) == 1
