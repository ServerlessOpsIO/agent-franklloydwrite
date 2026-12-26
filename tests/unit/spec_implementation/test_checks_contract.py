"""Following the pull request's required checks until it is ready for review, without being asked again.

FR-009, FR-010, the completion part of SC-003, and SC-004 in
specs/002-speckit-implementation/spec.md.
"""

import json

import pytest

from common.spec_implementation import BLOCKED, CLOSED, PAUSED, READY, WATCHING
from common.spec_implementation import journal as journals
from conftest import (BRANCH, ISSUE, SLUG, SPEC_DIR, blocked, correct, correction, go_on, head_of, kinds, marks,
                      restarted, send, taken, the_run, waiting, work_on)

HOUR = 60 * 60
ACTIONS = 15368  # the app that reports the repository's checks
COMMENTS = f"/repos/{SLUG}/issues/{ISSUE}/comments"


head = head_of


def corrections(runner):
    return [started for started in runner.invoked if started["mode"] != "implementation"]


# --- pending, passing, and ready -----------------------------------------------------


def test_pending_checks_are_followed_across_restarts_with_no_further_message(workflow, opened, github, look, notices):
    github.require("build", app_id=ACTIONS)
    github.check(head(github), "build")  # still running
    for _ in range(3):
        look()
    assert the_run(workflow).state == WATCHING and marks(github, workflow, journals.READY) == []
    assert notices.codes() == ["started", "pr_opened"]  # nothing is said while it only waits

    # Every process is replaced. What was being followed is in the table, not in anyone's memory.
    from common.spec_implementation import dispatch
    again = restarted(workflow)
    github.check(head(github), "build", "success")
    workflow.clock.advance(301)
    dispatch.tick(again)

    run = the_run(workflow)
    assert run.state == READY and run.watch["ready_head"] == head(github)
    [ready] = marks(github, workflow, journals.READY)
    assert run.pr["url"] in ready["body"] and "ready for review" in ready["body"].lower()
    assert kinds(github, workflow) == [journals.START, journals.PR_OPENED, journals.READY]
    assert notices.codes() == ["started", "pr_opened", "ready"]
    assert notices.sent[-1][2]["pull"] == run.pr["url"]
    snapshot = run.watch["snapshot"]
    assert snapshot["required_contexts"] == ["build"] and snapshot["source_ids"] == {"build": ACTIONS}
    assert snapshot["outcomes"] == {"build": "pass"} and snapshot["observed_at"] == workflow.clock()


def test_looking_again_and_again_says_ready_once_and_merges_nothing(workflow, opened, github, look, tick, notices):
    github.require("build")
    github.check(head(github), "build", "success")
    look()
    tick()
    for _ in range(4):
        look()

    assert len(marks(github, workflow, journals.READY)) == 1 and notices.codes().count("ready") == 1
    assert the_run(workflow).state == READY and the_run(workflow).due_at is not None  # still looked at
    [pull] = github.open_pulls()
    assert pull["merged"] is False
    assert not any("/merge" in path for _, path in github.writes())


def test_no_required_checks_at_all_is_ready_when_that_was_read_and_not_assumed(workflow, opened, github, look):
    look()
    run = the_run(workflow)
    assert run.state == READY and run.watch["snapshot"]["required_contexts"] == []
    assert run.watch["snapshot"]["state"] == "none"
    assert len(marks(github, workflow, journals.READY)) == 1


@pytest.mark.parametrize("unreadable", [
    f"GET /repos/{SLUG}/rules/branches/main", f"GET /repos/{SLUG}/branches/main",
])
def test_required_checks_that_cannot_be_read_are_never_taken_for_none(workflow, opened, github, look, notices,
                                                                     unreadable):
    github.fail(unreadable, status=403, times=50)
    look()

    run = the_run(workflow)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("checks", "unobservable")
    assert marks(github, workflow, journals.READY) == [] and notices.codes()[-1] == "blocked"
    [said] = marks(github, workflow, journals.BLOCKER)
    assert "required checks" in said["body"].lower()


def test_check_results_that_cannot_be_read_block_and_say_so_on_the_issue(workflow, opened, github, look):
    github.require("build")
    github.fail(f"/commits/{head(github)}/check-runs", status=403, times=50)
    look()
    assert the_run(workflow).state == BLOCKED and marks(github, workflow, journals.READY) == []
    assert len(marks(github, workflow, journals.BLOCKER)) == 1


def test_github_being_down_for_a_while_is_waited_out_and_blocks_nothing(workflow, opened, github, look, notices):
    github.require("build")
    github.check(head(github), "build", "success")
    github.fail(f"GET /repos/{SLUG}/rules/branches/main", status=503)
    look()
    assert the_run(workflow).state == WATCHING and marks(github, workflow, journals.BLOCKER) == []
    look(HOUR)
    assert the_run(workflow).state == READY and "blocked" not in notices.codes()


def test_a_required_check_counts_only_from_its_required_source(workflow, opened, github, look):
    github.require("build", app_id=ACTIONS)
    github.check(head(github), "build", "success", app_id=999)  # the right name, from another app
    github.status(head(github), "build", "success")             # and as a bare status, from who knows whom
    look()
    run = the_run(workflow)
    assert run.state == WATCHING and run.watch["snapshot"]["outcomes"] == {"build": "pending"}

    github.check(head(github), "build", "success", app_id=ACTIONS)
    look()
    assert the_run(workflow).state == READY


def test_a_required_status_with_no_required_source_may_be_a_status_or_a_check(workflow, opened, github, look):
    github.require("build")
    github.require("deploy/preview", classic=True)  # the older kind of protection counts as well
    github.check(head(github), "build", "success", app_id=999)
    look()
    assert the_run(workflow).watch["snapshot"]["outcomes"] == {"build": "pass", "deploy/preview": "pending"}
    github.status(head(github), "deploy/preview", "success")
    look()
    assert the_run(workflow).state == READY


def test_a_result_on_the_test_merge_commit_counts_only_when_that_merge_is_of_this_head(workflow, opened, github, look):
    github.require("ci/merge")
    [pull] = github.open_pulls()
    # A test merge of an older state of the branch says nothing about this head.
    stale = github._commit({}, [github.branches["main"], github.commits[head(github)]["parents"][0]], "merge", "github")
    github.status(stale, "ci/merge", "success")
    pull["merge_sha"] = stale
    look()
    assert the_run(workflow).state == WATCHING

    merge = github._commit({}, [github.branches["main"], head(github)], "merge", "github")
    github.status(merge, "ci/merge", "success")
    pull["merge_sha"] = merge
    look()
    run = the_run(workflow)
    assert run.state == READY and run.pr["test_merge_sha"] == merge


def test_six_hours_pending_tells_the_requester_and_pauses_until_they_say_to_resume(
        workflow, opened, github, look, notices, requester, other_requester):
    github.require("build")
    github.check(head(github), "build")
    look()
    look(6 * HOUR - 600)
    assert the_run(workflow).state == WATCHING and "checks_pending" not in notices.codes()
    look(600)

    run = the_run(workflow)
    assert run.state == PAUSED and run.due_at is None  # nothing looks at it by itself any more
    assert notices.codes()[-1] == "checks_pending" and marks(github, workflow, journals.READY) == []
    github.check(head(github), "build", "success")
    look(HOUR)
    assert the_run(workflow).state == PAUSED  # passing meanwhile changes nothing until they say so

    assert waiting(workflow, requester) == [(SLUG, ISSUE, SPEC_DIR, "pending_checks", requester.reply_context)]
    asked = work_on(workflow, requester)
    assert asked.code == "paused" and "?" in asked.text and "exactly" not in asked.text
    theirs = work_on(workflow, other_requester)
    assert theirs.code == "paused" and "?" not in theirs.text  # it is not for them to answer
    assert go_on(workflow, other_requester).code == "not_outstanding"
    assert the_run(workflow).state == PAUSED
    assert go_on(workflow, requester).code == "resumed" and waiting(workflow, requester) == []
    again = go_on(workflow, requester)
    assert again.code == "not_outstanding" and "already said yes" in again.text
    look()
    assert the_run(workflow).state == READY and len(marks(github, workflow, journals.READY)) == 1


def paused(workflow, github, look):
    github.require("build")
    github.check(head(github), "build")
    look()
    look(6 * HOUR)
    assert the_run(workflow).state == PAUSED


def test_a_pull_request_that_changed_while_it_was_paused_is_asked_about_again(
        workflow, opened, github, look, requester):
    paused(workflow, github, look)
    github.push(BRANCH, {"src/theirs.py": "x = 1\n"}, author="someone-else")
    outcome = go_on(workflow, requester)
    assert outcome.code == "paused" and outcome.detail["changed"] is True and "has changed" in outcome.text
    run = the_run(workflow)
    assert run.state == PAUSED and run.due_at is None and run.watch["paused"]["head"] == head(github)
    assert len(waiting(workflow, requester)) == 1
    assert go_on(workflow, requester).code == "resumed"
    look()
    assert the_run(workflow).state == BLOCKED  # and what following it then finds is said as ever


@pytest.mark.parametrize("status, reason", [(503, "unavailable"), (403, "denied")])
def test_a_yes_changes_nothing_while_the_pull_request_cannot_be_read(
        workflow, opened, github, look, requester, status, reason):
    paused(workflow, github, look)
    before = vars(the_run(workflow))
    github.fail(pull_path(github), status=status)
    outcome = go_on(workflow, requester)
    assert outcome.code == "unresolved" and outcome.detail == {"reason": reason}
    assert vars(the_run(workflow)) == before and len(waiting(workflow, requester)) == 1


# --- failures ----------------------------------------------------------------------------


def test_a_required_failure_gets_one_correction_and_the_new_head_is_what_is_checked(workflow, opened, github, look,
                                                                                   notices):
    github.require("build", app_id=ACTIONS)
    before = head(github)
    github.check(before, "build", "failure")
    look()

    runner = workflow.runner
    job = runner.job()
    assert (job["mode"], job["command"], job["checkout_sha"]) == ("ci_correction", "/speckit-implement", before)
    assert job["scope"]["reference"] == {"check": "build"}
    answer = correct(runner)
    assert taken(answer) and answer["ack"]["sha"] == head(github) != before

    run = the_run(workflow)
    last = run.commits[-1]
    assert last["correction_reference"] == {"check": "build"} and last["mode"] == "ci_correction"
    assert "build" in github.commits[head(github)]["message"]
    assert run.invocations[-1]["mode"] == "ci_correction" and run.invocations[-1]["reference"] == {"check": "build"}
    assert [started["mode"] for started in runner.invoked] == ["implementation", "ci_correction"]

    # The old head's failure is not the new head's result, and neither is ready yet.
    look()
    run = the_run(workflow)
    assert run.state == WATCHING and run.pr["observed_head_sha"] == head(github)
    assert run.watch["snapshot"]["outcomes"] == {"build": "pending"} and marks(github, workflow, journals.READY) == []

    github.check(head(github), "build", "success")
    look()
    assert the_run(workflow).state == READY
    assert kinds(github, workflow) == [journals.START, journals.PR_OPENED, journals.READY]
    assert len(corrections(runner)) == 1 and len(github.open_pulls()) == 1


def test_a_check_that_still_fails_after_its_correction_is_reported_and_not_tried_again(workflow, opened, github, look,
                                                                                      notices):
    github.require("build")
    github.check(head(github), "build", "failure")
    look()
    correct(workflow.runner)
    github.check(head(github), "build", "failure")  # the corrective commit fails the same check
    look()

    run = the_run(workflow)
    assert run.state == WATCHING and marks(github, workflow, journals.READY) == []
    [said] = marks(github, workflow, journals.BLOCKER)
    assert "build" in said["body"] and notices.codes()[-1] == "check_unresolved"

    # Not on a later look, and not after every process was replaced.
    from common.spec_implementation import dispatch
    again = restarted(workflow)
    for _ in range(3):
        workflow.clock.advance(301)
        dispatch.tick(again)
    assert len(corrections(workflow.runner)) == 1 and len(workflow.runner.launched) == 2
    assert len(marks(github, workflow, journals.BLOCKER)) == 1 and notices.codes().count("check_unresolved") == 1
    assert the_run(workflow).state == WATCHING


def test_only_a_pass_and_then_a_later_failure_allows_another_correction(workflow, opened, github, look):
    github.require("build")
    github.check(head(github), "build", "failure")
    look()
    correct(workflow.runner)
    github.check(head(github), "build", "success")
    look()
    assert the_run(workflow).state == READY

    github.check(head(github), "build", "failure")  # it passed; now it fails again
    look()
    assert len(workflow.runner.launched) == 3 and workflow.runner.job()["mode"] == "ci_correction"
    correct(workflow.runner, changes={"src/cart.py": "TOTAL = 3\n"})

    # Readiness was reported for a head that is no longer the head: the issue says so, and then says ready anew.
    run = the_run(workflow)
    assert run.state == WATCHING
    [pending] = marks(github, workflow, journals.READINESS_PENDING)
    assert head(github)[:7] in pending["body"]
    github.check(head(github), "build", "success")
    look()
    assert the_run(workflow).state == READY and len(marks(github, workflow, journals.READY)) == 2
    assert kinds(github, workflow) == [journals.START, journals.PR_OPENED, journals.READY,
                                       journals.READINESS_PENDING, journals.READY]


def test_a_correction_the_command_cannot_make_is_reported_and_not_tried_again(workflow, opened, github, look, notices):
    github.require("build")
    github.check(head(github), "build", "failure")
    look()
    assert taken(workflow.runner.invoke())
    send(workflow.runner, blocked("validate", "tests_failed"))

    run = the_run(workflow)
    assert run.state == WATCHING  # the pull request is still open and still followed
    for _ in range(2):
        look()
    assert len(workflow.runner.launched) == 2 and len(marks(github, workflow, journals.BLOCKER)) == 1
    assert marks(github, workflow, journals.READY) == [] and notices.codes().count("check_unresolved") == 1


def test_a_correction_github_refuses_to_take_is_not_published_and_not_tried_again(workflow, opened, github, look,
                                                                                  notices):
    github.require("build")
    before, asked = head(github), len(github.token_requests)
    github.check(before, "build", "failure")
    look()
    github.fail(f"PATCH /repos/{SLUG}/git/refs", status=403)
    answer = correct(workflow.runner)

    assert (answer["blocker"]["step"], answer["blocker"]["reason"]) == ("push", "refused")
    assert head(github) == before and len(corrections(workflow.runner)) == 1
    for _ in range(2):
        look()
    assert head(github) == before and len(workflow.runner.launched) == 2
    assert marks(github, workflow, journals.READY) == [] and "ready" not in notices.codes()
    # Being refused brings no wider token: each one asked for is the one before it.
    assert all(held == github.token_requests[0] for held in github.token_requests[asked:])


def test_a_correction_whose_runner_never_reports_is_given_up_and_reported(workflow, opened, github, look, clock):
    from common.spec_implementation import jobs
    github.require("build")
    github.check(head(github), "build", "failure")
    look()
    look(jobs.JOB_SECONDS + 1)
    look()
    assert len(workflow.runner.launched) == 2 and len(marks(github, workflow, journals.BLOCKER)) == 1
    assert the_run(workflow).state == WATCHING


def test_an_optional_failure_is_reported_and_is_neither_corrected_nor_in_the_way(workflow, opened, github, look,
                                                                               notices):
    github.require("build")
    github.check(head(github), "build", "success")
    github.check(head(github), "lint", "failure")
    github.status(head(github), "coverage", "failure")
    look()

    run = the_run(workflow)
    assert run.state == READY and len(workflow.runner.launched) == 1  # no correction was started
    assert run.watch["snapshot"]["optional_failures"] == ["coverage", "lint"]
    [ready] = marks(github, workflow, journals.READY)
    assert "lint" in ready["body"] and "coverage" in ready["body"]
    assert notices.sent[-1][2]["optional_failures"] == ["coverage", "lint"]


def test_a_correction_for_another_check_than_the_one_that_failed_is_not_published(workflow, opened, github, look):
    github.require("build")
    github.check(head(github), "build", "failure")
    look()
    before = head(github)
    assert taken(workflow.runner.invoke())
    [answer] = send(workflow.runner, correction(reference={"check": "lint"}))
    assert answer == {"error": "wrong_scope"} and head(github) == before


# --- pull requests that are not as they were left ---------------------------------------


@pytest.mark.parametrize("merged", [False, True])
def test_a_closed_pull_request_is_no_longer_followed_and_is_not_called_ready(workflow, opened, github, look, notices,
                                                                            merged):
    github.require("build")
    [pull] = github.open_pulls()
    pull.update(state="closed", merged=merged)  # a person closed or merged it
    github.check(head(github), "build", "success")
    look()

    run = the_run(workflow)
    assert run.state == CLOSED and run.due_at is None and run.pr["state"] == ("merged" if merged else "closed")
    assert marks(github, workflow, journals.READY) == [] and notices.codes()[-1] == "closed"
    writes = github.writes()
    look(HOUR)
    assert github.writes() == writes


@pytest.mark.parametrize("merged", [False, True])
def test_a_check_is_not_corrected_on_a_pull_request_that_was_closed_meanwhile(workflow, opened, github, look, notices,
                                                                             merged):
    github.require("build")
    github.check(head(github), "build", "failure")
    look()
    assert taken(workflow.runner.invoke())
    before = head(github)
    [pull] = github.open_pulls()
    pull.update(state="closed", merged=merged)
    [answer] = send(workflow.runner, correction())

    assert (answer["blocker"]["step"], answer["blocker"]["reason"]) == ("correction", "closed")
    assert head(github) == before
    look()
    assert the_run(workflow).state == CLOSED and notices.codes()[-1] == "closed"


def test_a_head_someone_else_pushed_is_reported_and_not_adopted(workflow, opened, github, look, notices):
    github.require("build")
    theirs = github.push(BRANCH, {"src/other.py": "X = 1\n"}, author="a-person")
    github.check(theirs, "build", "success")
    look()

    run = the_run(workflow)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("pull_request", "diverged")
    assert run.branch["recorded_head"] != theirs and marks(github, workflow, journals.READY) == []
    assert len(marks(github, workflow, journals.BLOCKER)) == 1 and notices.codes()[-1] == "blocked"


# --- milestones that could not be recorded ------------------------------------------------


def test_ready_is_not_claimed_until_every_milestone_is_on_the_issue(workflow, begun, github, look, notices):
    from conftest import complete, first_group, second_group
    send(begun, first_group(), second_group())
    github.fail(f"POST {COMMENTS}", status=403, times=2)  # the pull-request comment fails, twice
    send(begun, complete())
    look()  # the checks would allow it, and the issue still lacks the pull-request comment

    run = the_run(workflow)
    assert run.state == WATCHING and marks(github, workflow, journals.READY) == []
    assert "ready" not in notices.codes()
    look()
    look()
    assert the_run(workflow).state == READY
    assert kinds(github, workflow) == [journals.START, journals.PR_OPENED, journals.READY]


def test_a_ready_comment_that_cannot_be_posted_is_not_readiness_and_is_tried_again(workflow, opened, github, look,
                                                                                  notices):
    github.fail(f"POST {COMMENTS}", status=403)
    look()
    run = the_run(workflow)
    assert run.state == WATCHING and [held["kind"] for held in run.unreported] == [journals.READY]
    assert notices.codes()[-1] == "milestone_unreported" and "ready" not in notices.codes()

    look()
    assert the_run(workflow).state == READY and the_run(workflow).unreported == []
    assert len(marks(github, workflow, journals.READY)) == 1 and notices.codes().count("ready") == 1


def test_what_is_kept_of_the_checks_is_names_and_outcomes(workflow, opened, github, look, table):
    github.require("build")
    github.check(head(github), "build", "success")
    look()
    kept = json.dumps([json.loads(item) for item in table.items.values()])
    for never in ("ghs_", "TOTAL = 1", "RECEIPT", "# A shop"):
        assert never not in kept


# --- access that is denied while the pull request is followed (spec 007) -------------------


def pull_path(github):
    return f"GET /repos/{SLUG}/pulls/{github.open_pulls()[0]['number']}"


def test_a_pull_request_that_may_not_be_read_any_more_is_not_called_ready(workflow, opened, github, look, notices):
    github.fail(pull_path(github), status=403)
    look()
    run = the_run(workflow)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("pull_request", "denied")
    assert marks(github, workflow, journals.READY) == [] and notices.codes()[-1] == "blocked"
    assert "pull_request" in notices.sent[-1][2]["confirmed"]  # it is open, and that stays said
    before = len(github.calls)
    look(3600)
    assert len(github.calls) == before and notices.codes().count("blocked") == 1


def test_a_ready_message_that_waits_is_given_up_when_access_is_lost(workflow, opened, github, look, notices):
    notices.failing = True
    look()  # the issue says ready, and the message does not arrive
    notices.failing = False
    assert the_run(workflow).state == READY
    github.gone = True
    for _ in range(3):
        look()
    run = the_run(workflow)
    assert run.state == BLOCKED and run.blocker["reason"] == "denied" and "ready" not in notices.codes()
    assert [held["state"] for held in run.notices if held["kind"] == "ready"] == ["superseded"]


def test_checks_that_may_not_be_read_for_want_of_a_token_are_denied_and_not_waited_for(workflow, opened, github, look):
    look()
    workflow.app._tokens.clear()
    workflow._hubs.clear()
    github.answer(f"GET /repos/{SLUG}/installation", {"id": 1, "app_slug": "x", "suspended_at": "2026-01-01"})
    look()
    assert the_run(workflow).blocker["reason"] == "denied"


@pytest.mark.parametrize("on", ["/tarball/", "/contents/.claude/"])
def test_a_correction_that_is_denied_what_it_needs_stops_the_run_and_does_not_spend_its_one_attempt(
        workflow, opened, github, look, on):
    github.require("build")
    github.check(head(github), "build", "failure")
    github.fail(on, status=403)
    look()
    run = the_run(workflow)
    assert run.state == BLOCKED and run.blocker["reason"] == "denied"
    assert run.watch["attempts"] == {} and len(workflow.runner.launched) == 1


def test_a_correction_that_may_not_be_published_for_want_of_access_stops_the_run(workflow, opened, github, look):
    github.require("build")
    github.check(head(github), "build", "failure")
    look()
    before = head(github)
    github.fail(pull_path(github), status=403)
    answer = correct(workflow.runner)
    assert answer["blocker"] == {"step": "pull_request", "reason": "denied", "detail": {"why": "forbidden"}}
    assert the_run(workflow).state == BLOCKED and head(github) == before
