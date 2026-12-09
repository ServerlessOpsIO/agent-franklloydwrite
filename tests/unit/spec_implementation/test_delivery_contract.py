"""Delivering the work: one commit for each task group, each pushed before the next is made, and then review.

FR-007, FR-008, FR-012 and the delivery part of SC-003 in
specs/002-speckit-implementation/spec.md.
"""

import pytest

from common.spec_implementation import BLOCKED, IMPLEMENTING, WATCHING
from common.spec_implementation import journal as journals
from conftest import (BOT, BRANCH, ISSUE, SLUG, SPEC_DIR, TASKS_MD, blocked, checkpoint, complete, first_group,
                      marked, second_group, send)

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
    (first, a), (second, b) = send(begun, one(), two())

    assert (first, second) == (200, 200)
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

    [(status, answer)] = send(begun, complete())

    assert status == 200 and answer["ack"]["sha"] == github.branches[BRANCH]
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
    [(status, answer)] = send(begun, complete())

    assert status == 409 and answer["blocker"]["reason"] == "tasks_unfinished"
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
    [(status, answer)] = send(begun, checkpoint(claimed, changes))

    assert status == 409 and answer["blocker"]["reason"] == reason
    assert stopped_at(workflow) == ("checkpoint", reason)
    assert github.history(BRANCH) == [] and github.open_pulls() == []
    assert the_run(workflow).commits == []


def test_a_task_that_was_done_cannot_be_marked_undone(workflow, begun, github):
    send(begun, one())
    undone = tasks("T002")  # T001, already published as done, is open again
    [(status, _)] = send(begun, checkpoint(["T002"], {"src/receipt.py": "RECEIPT = True\n", TASKS_MD: undone}))

    assert status == 409 and stopped_at(workflow) == ("checkpoint", "task_unmarked")
    assert len(github.history(BRANCH)) == 1


def test_a_task_group_with_nothing_changed_is_not_a_task_group(workflow, begun, github):
    [(status, _)] = send(begun, checkpoint(["T001"], {}))
    assert status == 409 and stopped_at(workflow) == ("checkpoint", "no_changes")
    assert github.history(BRANCH) == []


def test_without_a_task_baseline_no_work_is_taken(workflow, begun, github):
    run = the_run(workflow)
    run.planned_task_ids = []  # as when the Plan was waved through with no readable tasks
    workflow.store.save(run)
    [(status, _)] = send(begun, one())

    assert status == 409 and stopped_at(workflow) == ("checkpoint", "no_task_baseline")
    assert github.history(BRANCH) == []


@pytest.mark.parametrize("step", [
    lambda: checkpoint(["T001"], {"src/cart.py": "TOTAL = 1\n", TASKS_MD: tasks("T001")}, validation={"passed": False}),
    lambda: complete(validation={"passed": False}),
])
def test_work_that_failed_its_validation_is_not_published_and_not_completion(workflow, begun, github, step):
    [(status, answer)] = send(begun, step())

    assert status == 409 and answer["blocker"]["reason"] == "validation_failed"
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
    [(answered, answer)] = send(begun, two())

    assert answered == 409 and answer["blocker"]["step"] == "push"
    assert stopped_at(workflow) == ("push", "refused")
    run = the_run(workflow)
    assert len(run.commits) == 1 and run.branch["recorded_head"] == github.branches[BRANCH]
    assert len(github.history(BRANCH)) == 1  # the second commit is on no branch
    # The job is over: nothing more is taken from its runner, and so nothing can be called complete.
    assert send(begun, complete())[0][0] == 409
    assert github.open_pulls() == [] and journals.PR_OPENED not in the_run(workflow).milestones
    told = notices.sent[-1]
    assert told[1] == "blocked" and (told[2]["step"], told[2]["commits"]) == ("push", 1)
    assert [comment for comment in github.issue_comments(ISSUE)
            if journals.marker(run.run_id, journals.PR_OPENED) in comment["body"]] == []


def test_a_pull_request_that_cannot_be_opened_is_reported_and_no_milestone_is_claimed(workflow, begun, github, notices):
    send(begun, one(), two())
    github.fail(f"POST {PULLS}", status=403)
    [(status, answer)] = send(begun, complete())

    assert status == 409 and answer["blocker"]["step"] == "pull_request"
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
    [(status, _)] = send(begun, complete())

    assert status == 200 and len(github.open_pulls()) == 1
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
    from src.spec_runner import checkpoint as runner_side
    main, job_id = github.branches["main"], the_run(workflow).job["job_id"]
    (_, a), (_, b), (_, c) = send(begun, one(), two(), complete())

    first = runner_side.acknowledged(a["ack"], job_id, main, "checkpoint")
    second = runner_side.acknowledged(b["ack"], job_id, first, "checkpoint")
    assert second == github.branches[BRANCH] and first == github.commits[second]["parents"][0]
    # A completion that changes nothing more is acknowledged at the head it found.
    assert runner_side.acknowledged(c["ack"], job_id, second, "validated_complete") == second
    # And one unit's acknowledgement is not another's.
    assert runner_side.acknowledged(a["ack"], job_id, first, "checkpoint") is None
