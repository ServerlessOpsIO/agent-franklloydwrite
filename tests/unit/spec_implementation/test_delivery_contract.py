"""Delivering the work: one commit for each task group, each pushed before the next is made, and then review.

FR-007, FR-008, FR-012 and the delivery part of SC-003 in
specs/002-speckit-implementation/spec.md.
"""

import pytest

from common.spec_implementation import BLOCKED, IMPLEMENTING, WATCHING
from common.spec_implementation import journal as journals
from conftest import (BOT, BRANCH, ISSUE, ISSUE_REQUEST, RESUME, SKILL_PATH, SLUG, SPEC_DIR, TASKS_MD, blocked,
                      checkpoint, complete, first_group, marked, second_group, send, taken)

REFS = f"/repos/{SLUG}/git/refs"
PULLS = f"/repos/{SLUG}/pulls"
COMMENTS = f"/repos/{SLUG}/issues/{ISSUE}/comments"

tasks, one, two = marked, first_group, second_group


def the_run(workflow):
    return workflow.store.load(1001, SPEC_DIR)


def published(github):
    """The commits on the implementation branch that main does not have, oldest first."""
    return [github.commits[commit] for commit in github.history(BRANCH)]


def stopped_at(workflow):
    run = the_run(workflow)
    assert run.state == BLOCKED
    return run.blocker["step"], run.blocker["reason"]


# --- task groups become commits ----------------------------------------------------


def test_each_task_group_is_one_commit_that_names_its_tasks(workflow, begun, github):
    main = github.branches["main"]
    a, b = send(begun, one(), two())

    assert taken(a) and taken(b)
    history = published(github)
    assert [commit["author"] for commit in history] == [BOT, BOT]
    assert "T001" in history[0]["message"] and "T002" not in history[0]["message"]
    assert "T002" in history[1]["message"] and "T003" in history[1]["message"]
    assert all(SPEC_DIR in commit["message"] and f"#{ISSUE}" in commit["message"] for commit in history)
    assert github.files(BRANCH)["src/cart.py"] == "TOTAL = 1\n"
    assert github.files(BRANCH)["src/receipt.py"] == "RECEIPT = True\n"
    assert github.files("main")["src/cart.py"] == "TOTAL = 0\n"  # main is as it was

    # The acknowledgement names what was published, and the next unit goes on top of it.
    assert (a["ack"]["sha"], a["ack"]["task_ids"]) == (github.commits[github.branches[BRANCH]]["parents"][0], ["T001"])
    assert (b["ack"]["sha"], b["ack"]["task_ids"]) == (github.branches[BRANCH], ["T002", "T003"])

    run = the_run(workflow)
    assert [(c["order"], c["task_ids"], c["publication_status"]) for c in run.commits] == [
        (1, ["T001"], "confirmed"), (2, ["T002", "T003"], "confirmed")]
    assert run.commits[0]["expected_parent"] == main
    assert run.commits[1]["expected_parent"] == run.commits[0]["created_sha"]
    assert run.commits[1]["created_sha"] == run.branch["recorded_head"] == github.branches[BRANCH]
    assert all(len(c["artifact_digest"]) == 64 and c["correction_reference"] is None for c in run.commits)
    assert run.state == IMPLEMENTING and github.open_pulls() == []


def test_a_commit_is_pushed_and_confirmed_before_the_next_is_made(workflow, begun, github):
    send(begun, one())
    # Before the second group is even reported, the first is on the branch and recorded.
    first = the_run(workflow).commits[0]["created_sha"]
    assert github.branches[BRANCH] == first and the_run(workflow).branch["recorded_head"] == first

    send(begun, two())
    made = [index for index, (method, path, _) in enumerate(github.calls)
            if method == "POST" and path == f"/repos/{SLUG}/git/commits"]
    moved = [index for index, (method, path, _) in enumerate(github.calls)
             if method == "PATCH" and path.startswith(REFS)]
    assert len(made) == len(moved) == 2
    assert made[0] < moved[0] < made[1] < moved[1]


def test_nothing_is_written_by_force_or_to_main_and_nothing_is_merged(workflow, begun, github):
    send(begun, one(), two(), complete())
    # The stand-in fails the test on a forced update, a write to main or to a workflow file, and a merge.
    assert github.broken == []
    assert not any("/merge" in path or path.endswith("/merges") for _, path in github.writes())


# --- review opens when everything is pushed --------------------------------------------


def test_the_pull_request_opens_only_after_all_of_it_is_pushed(workflow, begun, github, notices):
    send(begun, one(), two())
    assert github.open_pulls() == [] and "pr_opened" not in notices.codes()

    [answer] = send(begun, complete())

    assert taken(answer) and answer["ack"]["sha"] == github.branches[BRANCH]
    [pull] = github.open_pulls()
    assert (pull["base"], pull["head"], pull["user"]) == ("main", BRANCH, BOT)
    assert f"#{ISSUE}" in pull["body"] and SPEC_DIR in pull["body"]
    assert "T001" in pull["body"] and "T003" in pull["body"]

    run = the_run(workflow)
    assert run.pr["number"] == pull["number"] and run.pr["id"] == pull["id"]
    assert run.pr["url"] == f"https://github.com/{SLUG}/pull/{pull['number']}"
    assert (run.pr["base_ref"], run.pr["head_ref"], run.pr["state"]) == ("main", BRANCH, "open")
    assert run.pr["observed_head_sha"] == github.branches[BRANCH]
    # The pull request is opened after the last push, never before.
    opened = [index for index, (method, path, _) in enumerate(github.calls) if (method, path) == ("POST", PULLS)]
    moved = [index for index, (method, path, _) in enumerate(github.calls)
             if method == "PATCH" and path.startswith(REFS)]
    assert len(opened) == 1 and opened[0] > max(moved)


def test_the_issue_records_the_start_and_then_the_open_pull_request_with_its_link(workflow, begun, github):
    send(begun, one(), two(), complete())

    run = the_run(workflow)
    start, opened = sorted(github.issue_comments(ISSUE), key=lambda comment: comment["id"])
    assert journals.marker(run.run_id, journals.START) in start["body"]
    assert journals.marker(run.run_id, journals.PR_OPENED) in opened["body"]
    assert run.pr["url"] in opened["body"]
    assert set(run.milestones) == {journals.START, journals.PR_OPENED}


def test_an_open_pull_request_is_reported_and_is_not_completion(workflow, begun, github, notices):
    send(begun, one(), two(), complete())

    run = the_run(workflow)
    assert run.state == WATCHING and run.due_at is not None  # its checks are still to be followed
    assert notices.codes() == ["started", "pr_opened"]
    told = notices.sent[-1][2]
    assert told["pull"] == run.pr["url"] and told["reported"] is True
    assert journals.READY not in run.milestones
    shown = " ".join(comment["body"] for comment in github.issue_comments(ISSUE)).lower()
    assert "ready for review" not in shown and "complete" not in shown


def test_changes_made_after_the_last_task_are_a_commit_that_follows_that_task_group(workflow, begun, github):
    send(begun, one(), two(), complete(changes={"README.md": "# A shop, documented and tidied\n"}))

    history = published(github)
    assert len(history) == 3
    assert "T002" in history[2]["message"] and "T003" in history[2]["message"]
    run = the_run(workflow)
    assert run.commits[2]["task_ids"] == ["T002", "T003"] and run.commits[2]["follow_up"] is True
    assert len(github.open_pulls()) == 1 and run.pr["observed_head_sha"] == run.commits[2]["created_sha"]


# --- evidence that does not hold ---------------------------------------------------------


def test_completion_with_planned_tasks_unfinished_is_not_completion(workflow, begun, github, notices):
    send(begun, one())
    [answer] = send(begun, complete())

    assert answer["blocker"]["reason"] == "tasks_unfinished"
    assert stopped_at(workflow) == ("validate", "tasks_unfinished")
    assert github.open_pulls() == [] and len(github.history(BRANCH)) == 1
    assert notices.codes() == ["started", "blocked"]
    assert journals.PR_OPENED not in the_run(workflow).milestones


@pytest.mark.parametrize("claimed, marked, reason", [
    (["T002"], tasks("T001"), "task_evidence_mismatch"),            # says one task, marks another
    (["T001"], tasks("T001", "T002"), "task_evidence_mismatch"),    # marks more than it says
    (["T001", "T002"], tasks("T001"), "task_evidence_mismatch"),    # says more than it marks
    (["T009"], tasks("T001"), "task_evidence_mismatch"),            # a task nobody planned
    (["T001"], None, "task_evidence_mismatch"),                     # marks nothing
    (["T001"], tasks("T001") + "- [X] T004 An extra task\n", "task_ids_changed"),
    (["T001"], tasks("T001").replace("- [ ] T003 Document both in `README.md`\n", ""), "task_ids_changed"),
])
def test_task_evidence_that_contradicts_the_plan_publishes_nothing(workflow, begun, github, claimed, marked, reason):
    changes = {"src/cart.py": "TOTAL = 1\n"}
    if marked is not None:
        changes[TASKS_MD] = marked
    [answer] = send(begun, checkpoint(claimed, changes))

    assert answer["blocker"]["reason"] == reason
    assert stopped_at(workflow) == ("checkpoint", reason)
    assert github.history(BRANCH) == [] and github.open_pulls() == []
    assert the_run(workflow).commits == []


def test_a_task_that_was_done_cannot_be_marked_undone(workflow, begun, github):
    send(begun, one())
    undone = tasks("T002")  # T001, already published as done, is open again
    [answer] = send(begun, checkpoint(["T002"], {"src/receipt.py": "RECEIPT = True\n", TASKS_MD: undone}))

    assert not taken(answer) and stopped_at(workflow) == ("checkpoint", "task_unmarked")
    assert len(github.history(BRANCH)) == 1


def test_a_task_group_with_nothing_changed_is_not_a_task_group(workflow, begun, github):
    [answer] = send(begun, checkpoint(["T001"], {}))
    assert not taken(answer) and stopped_at(workflow) == ("checkpoint", "no_changes")
    assert github.history(BRANCH) == []


def test_without_a_task_baseline_no_work_is_taken(workflow, begun, github):
    run = the_run(workflow)
    run.planned_task_ids = []  # as when the Plan was waved through with no readable tasks
    workflow.store.save(run)
    [answer] = send(begun, one())

    assert not taken(answer) and stopped_at(workflow) == ("checkpoint", "no_task_baseline")
    assert github.history(BRANCH) == []


@pytest.mark.parametrize("step", [
    lambda: checkpoint(["T001"], {"src/cart.py": "TOTAL = 1\n", TASKS_MD: tasks("T001")}, validation={"passed": False}),
    lambda: complete(validation={"passed": False}),
])
def test_work_that_failed_its_validation_is_not_published_and_not_completion(workflow, begun, github, step):
    [answer] = send(begun, step())

    assert answer["blocker"]["reason"] == "validation_failed"
    assert stopped_at(workflow) == ("validate", "validation_failed")
    assert github.history(BRANCH) == [] and github.open_pulls() == []


def test_the_command_s_own_blocker_after_some_work_keeps_what_was_published(workflow, begun, github, notices):
    send(begun, one(), blocked("validate", "tests_failed"))

    run = the_run(workflow)
    assert (run.blocker["step"], run.blocker["reason"], run.blocker["source"]) == ("validate", "tests_failed", "skill")
    assert len(github.history(BRANCH)) == 1 and github.open_pulls() == []
    told = notices.sent[-1][2]
    assert told["confirmed"] == ["branch", "start_comment", "commits"] and told["commits"] == 1


# --- a push or a pull request that fails ------------------------------------------------


@pytest.mark.parametrize("status", [403, 422])
def test_a_rejected_push_stops_there_and_no_pull_request_is_opened(workflow, begun, github, notices, status):
    send(begun, one())
    github.fail(f"PATCH {REFS}", status=status)
    [answer] = send(begun, two())

    assert answer["blocker"]["step"] == "push"
    assert stopped_at(workflow) == ("push", "refused")
    run = the_run(workflow)
    assert len(run.commits) == 1 and run.branch["recorded_head"] == github.branches[BRANCH]
    assert len(github.history(BRANCH)) == 1  # the second commit is on no branch
    # The job is over: nothing more is taken from its attempt, and so nothing can be called complete.
    assert send(begun, complete()) == [{"error": "finished"}]
    assert github.open_pulls() == [] and journals.PR_OPENED not in the_run(workflow).milestones
    told = notices.sent[-1]
    assert told[1] == "blocked" and (told[2]["step"], told[2]["commits"]) == ("push", 1)
    assert [comment for comment in github.issue_comments(ISSUE)
            if journals.marker(run.run_id, journals.PR_OPENED) in comment["body"]] == []


def test_a_pull_request_that_cannot_be_opened_is_reported_and_no_milestone_is_claimed(workflow, begun, github, notices):
    send(begun, one(), two())
    github.fail(f"POST {PULLS}", status=403)
    [answer] = send(begun, complete())

    assert answer["blocker"]["step"] == "pull_request"
    assert stopped_at(workflow) == ("pull_request", "refused")
    run = the_run(workflow)
    assert run.pr is None and github.open_pulls() == []
    assert journals.PR_OPENED not in run.milestones and len(github.issue_comments(ISSUE)) == 1
    # What was pushed stays pushed, and is said to be.
    assert len(run.commits) == 2 and len(github.history(BRANCH)) == 2
    assert notices.codes() == ["started", "blocked"]
    assert notices.sent[-1][2]["confirmed"] == ["branch", "start_comment", "commits"]


def test_an_open_pull_request_whose_issue_comment_fails_is_still_followed_and_the_requester_is_told(
        workflow, begun, github, notices, tick, clock):
    send(begun, one(), two())
    github.fail(f"POST {COMMENTS}", status=403)
    [answer] = send(begun, complete())

    assert taken(answer) and len(github.open_pulls()) == 1
    run = the_run(workflow)
    assert run.state == WATCHING and run.due_at is not None  # following the checks is not put off
    assert journals.PR_OPENED not in run.milestones
    assert [held["kind"] for held in run.unreported] == [journals.PR_OPENED]
    assert notices.codes() == ["started", "milestone_unreported", "pr_opened"]
    assert notices.sent[-1][2]["reported"] is False

    # The next look at the run posts it, once, and a later look does not post it again.
    for _ in range(3):
        clock.advance(600)
        tick()
    run = the_run(workflow)
    assert journals.PR_OPENED in run.milestones and run.unreported == []
    marked = [comment for comment in github.issue_comments(ISSUE)
              if journals.marker(run.run_id, journals.PR_OPENED) in comment["body"]]
    assert len(marked) == 1 and run.pr["url"] in marked[0]["body"]
    assert len(github.open_pulls()) == 1


# --- the acknowledgement is what the runner builds on -----------------------------------


def test_the_runner_takes_the_coordinator_s_acknowledgement_for_the_unit_it_sent(workflow, begun, github):
    from attempt import checkpoint as its_side
    main, job_id = github.branches["main"], the_run(workflow).job["job_id"]
    a, b, c = send(begun, one(), two(), complete())

    first = its_side.acknowledged(a["ack"], job_id, main, "checkpoint")
    second = its_side.acknowledged(b["ack"], job_id, first, "checkpoint")
    assert second == github.branches[BRANCH] and first == github.commits[second]["parents"][0]
    # A completion that changes nothing more is acknowledged at the head it found.
    assert its_side.acknowledged(c["ack"], job_id, second, "validated_complete") == second
    # And one unit's acknowledgement is not another's.
    assert its_side.acknowledged(a["ack"], job_id, first, "checkpoint") is None


# --- access that is denied on the way (spec 007) ------------------------------------------


def told(notices):
    """What was said when the run stopped: the one such message."""
    [detail] = [detail for _, code, detail in notices.sent if code == "blocked"]
    return detail


def stays_stopped(workflow, github, look):
    calls = len(github.calls)
    for _ in range(3):
        look(3600)
    assert the_run(workflow).state == BLOCKED and len(github.calls) == calls, "a denial is not tried again"


def without_a_token(workflow):
    workflow.app._tokens.clear()
    workflow._hubs.clear()


@pytest.mark.parametrize("on, status, step, confirmed", [
    ("/installation", 404, "repository", []),
    ("/access_tokens", 422, "repository", []),
    (f"/contents/{SKILL_PATH}", 403, "skill", []),
    ("/tarball/", 403, "checkout", []),
    (f"/repos/{SLUG}/issues/comments/", 403, "start_comment", ["branch"]),
])
def test_a_start_that_is_denied_something_stops_there_and_is_said_to_nobody_to_have_begun(
        workflow, requester, github, tick, look, notices, on, status, step, confirmed):
    workflow.handle(ISSUE_REQUEST, requester)
    without_a_token(workflow)
    github.fail(on, status=status)
    tick()
    assert stopped_at(workflow) == (step, "denied") and workflow.runner.launched == []
    assert notices.codes() == ["blocked"] and told(notices)["confirmed"] == confirmed
    assert journals.START not in the_run(workflow).milestones
    from common.spec_implementation import wording
    said = wording.notice("blocked", told(notices))
    assert "access" in said and "ready" not in said and str(status) not in said
    stays_stopped(workflow, github, look)
    assert len(github.token_requests) <= 2


@pytest.mark.parametrize("on", ["/installation", "/access_tokens", f"/contents/{SKILL_PATH}", "/tarball/"])
def test_a_start_that_meets_a_passing_failure_is_put_off_and_then_goes_on(workflow, requester, github, tick, look, on,
                                                                         notices):
    workflow.handle(ISSUE_REQUEST, requester)
    without_a_token(workflow)
    github.fail(on, status=503)
    tick()
    assert the_run(workflow).state not in (BLOCKED, IMPLEMENTING) and notices.codes() == []
    look()
    assert the_run(workflow).state == IMPLEMENTING and notices.codes() == ["started"]


@pytest.mark.parametrize("on, step", [
    (f"/contents/{TASKS_MD}", "publish"),
    (f"/git/ref/heads/{BRANCH}", "publish"),
    (f"GET /repos/{SLUG}/commits/", "commit"),
])
def test_work_that_may_not_be_published_any_more_stops_and_what_was_published_stays(
        workflow, begun, github, look, notices, on, step):
    send(begun, one())
    published = github.branches[BRANCH]
    github.fail(on, status=403)
    [answer] = send(begun, two())
    assert answer["blocker"]["reason"] == "denied" and stopped_at(workflow) == (step, "denied")
    assert github.branches[BRANCH] == published and github.open_pulls() == []
    assert told(notices)["commits"] == 1 and told(notices)["confirmed"] == ["branch", "start_comment", "commits"]
    assert send(begun, complete()) == [{"error": "finished"}]
    stays_stopped(workflow, github, look)


def test_a_pull_request_that_may_not_be_looked_for_is_not_opened_and_the_work_is_not_complete(
        workflow, begun, github, look, notices):
    send(begun, one(), two())
    github.fail(f"GET {PULLS}?", status=403)
    [answer] = send(begun, complete())
    assert answer["blocker"]["step"] == "pull_request" and stopped_at(workflow) == ("pull_request", "denied")
    assert github.open_pulls() == [] and "pr_opened" not in notices.codes()
    stays_stopped(workflow, github, look)


def test_access_that_is_lost_stops_the_work_with_no_other_token_and_given_back_it_goes_on(
        workflow, begun, requester, github, tick, notices):
    send(begun, one())
    github.gone, asked = True, len(github.token_requests)
    [answer] = send(begun, two())
    assert answer["blocker"]["reason"] == "denied" and stopped_at(workflow) == ("repository", "denied")
    assert len(github.token_requests) == asked and len(github.history(BRANCH)) == 1

    github.gone = False
    assert workflow.handle(ISSUE_REQUEST, requester).code == "awaiting_consent"
    assert workflow.handle(RESUME, requester).code == "queued"
    tick()
    begun.invoke()
    assert taken(send(begun, two(), complete())[-1])
    assert len(github.open_pulls()) == 1 and len(github.history(BRANCH)) == 2
    assert {str(request["permissions"]) for request in github.token_requests} == {str(workflow.app.permissions)}


def test_a_push_whose_answer_was_lost_is_settled_where_it_was_made_once_access_is_back(
        workflow, begun, requester, github, tick):
    github.fail(f"PATCH {REFS}", timeout=True, applied=True)
    github.fail(f"/git/ref/heads/{BRANCH}", status=403, after=1)  # before the push it is answered, and after it not
    [answer] = send(begun, one())
    assert answer["blocker"]["step"] == "push" and stopped_at(workflow) == ("push", "denied")
    assert the_run(workflow).publishing is not None and the_run(workflow).commits == []  # it is not known, and not said
    workflow.handle(ISSUE_REQUEST, requester)
    assert workflow.handle(RESUME, requester).code == "queued"
    tick()
    assert len(github.history(BRANCH)) == 1 and [c["task_ids"] for c in the_run(workflow).commits] == [["T001"]]


def test_a_command_that_is_not_seen_because_access_was_just_lost_is_not_called_missing(
        workflow, requester, github, tick, monkeypatch):
    workflow.handle(ISSUE_REQUEST, requester)
    send_on = github.send

    def losing(method, url, headers, body, timeout):
        github.gone = github.gone or "/contents/.claude/" in url
        return send_on(method, url, headers, body, timeout)
    monkeypatch.setattr(workflow.app, "send", losing)
    tick()
    assert stopped_at(workflow) == ("skill", "denied") and github.writes() == []
