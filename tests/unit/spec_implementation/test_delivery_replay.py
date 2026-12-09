"""Delivering the work when something goes wrong half way: nothing is written twice, and nothing by a stranger.

A write GitHub accepted and did not answer, a result sent again, a worker
that lost the run, a branch someone else moved, and changes proposed for
paths the workflow must not write.
"""

import json

import pytest

from common.spec_implementation import BLOCKED, IMPLEMENTING, WATCHING, Blocked
from common.spec_implementation import journal as journals
from common.spec_implementation.state import LEASE_SECONDS
from conftest import (BOT, BRANCH, ISSUE, ISSUE_REQUEST, RESUME, SLUG, SPEC_DIR, TASKS_MD, checkpoint, complete,
                      first_group, marked, second_group, send)

REFS = f"/repos/{SLUG}/git/refs"
REF = f"/repos/{SLUG}/git/ref/heads/"
COMMITS = f"/repos/{SLUG}/git/commits"
PULLS = f"/repos/{SLUG}/pulls"
COMMENTS = f"/repos/{SLUG}/issues/{ISSUE}/comments"


def the_run(workflow):
    return workflow.store.load(1001, SPEC_DIR)


def stopped_at(workflow):
    run = the_run(workflow)
    assert run.state == BLOCKED
    return run.blocker["step"], run.blocker["reason"]


def made(github, method, path):
    """How many times a write was sent to GitHub."""
    return len([1 for sent, where, _ in github.calls if sent == method and where.startswith(path)])


def marks(github, workflow, kind):
    mark = journals.marker(the_run(workflow).run_id, kind)
    return [comment for comment in github.issue_comments(ISSUE) if mark in comment["body"]]


def resume(workflow, requester, tick):
    """The requester asks again and says to resume; the scheduled function takes the run up."""
    assert workflow.handle(ISSUE_REQUEST, requester).code == "awaiting_consent"
    assert workflow.handle(RESUME, requester).code == "queued"
    tick()


# --- a write that was accepted and not answered -------------------------------------


def test_a_push_that_was_accepted_and_not_answered_is_confirmed_and_not_repeated(workflow, begun, github):
    github.fail(f"PATCH {REFS}", applied=True)
    [(status, answer)] = send(begun, first_group())

    assert status == 200 and answer["ack"]["sha"] == github.branches[BRANCH]
    assert len(github.history(BRANCH)) == 1 and made(github, "PATCH", REFS) == 1
    [commit] = the_run(workflow).commits
    assert commit["publication_status"] == "confirmed" and commit["created_sha"] == github.branches[BRANCH]


def test_a_commit_that_was_not_answered_for_is_asked_for_again_and_published_once(workflow, begun, github):
    github.fail(f"POST {COMMITS}", applied=True)
    [(status, answer)] = send(begun, first_group())
    # Taken, and not yet published: no branch was moved, and the runner holds the command.
    assert (status, answer) == (200, {"ack": None})
    assert the_run(workflow).state == IMPLEMENTING and github.history(BRANCH) == []

    [(status, answer)] = send(begun, first_group())
    assert status == 200 and answer["ack"]["task_ids"] == ["T001"]
    assert len(github.history(BRANCH)) == 1 and len(the_run(workflow).commits) == 1


def test_a_push_whose_outcome_cannot_be_learned_stops_and_a_resume_confirms_it_without_writing_again(
        workflow, begun, github, requester, tick, notices):
    github.fail(f"PATCH {REFS}", applied=True)
    github.fail(f"GET {REF}", status=503, after=1)  # the look before the push is answered; the one after is not
    [(status, answer)] = send(begun, first_group())

    assert status == 409 and answer["blocker"]["step"] == "push"
    assert stopped_at(workflow) == ("push", "unreadable")
    # GitHub has the commit, but nothing claims so until it is confirmed.
    assert len(github.history(BRANCH)) == 1 and the_run(workflow).commits == []
    assert notices.sent[-1][2]["confirmed"] == ["branch", "start_comment"]

    resume(workflow, requester, tick)

    run = the_run(workflow)
    assert run.state == IMPLEMENTING and made(github, "PATCH", REFS) == 1  # confirmed by looking, not by pushing
    assert [commit["task_ids"] for commit in run.commits] == [["T001"]]
    assert run.branch["recorded_head"] == github.branches[BRANCH]
    assert len(marks(github, workflow, journals.START)) == 1

    # A new job goes on from there, on top of what was published.
    runner = workflow.runner
    assert runner.invoke()[0] == 200 and runner.job()["checkout_sha"] == github.branches[BRANCH]
    assert send(runner, second_group(), complete())[-1][0] == 200
    assert len(github.history(BRANCH)) == 2 and len(github.open_pulls()) == 1


def test_a_pull_request_that_was_opened_and_not_answered_for_is_found_and_not_opened_twice(workflow, begun, github):
    send(begun, first_group(), second_group())
    github.fail(f"POST {PULLS}", applied=True)
    [(status, _)] = send(begun, complete())

    assert status == 200 and made(github, "POST", PULLS) == 1
    [pull] = github.open_pulls()
    run = the_run(workflow)
    assert run.pr["number"] == pull["number"] and run.state == WATCHING
    assert len(marks(github, workflow, journals.PR_OPENED)) == 1


def test_a_comment_that_was_posted_and_not_answered_for_is_found_and_not_posted_twice(workflow, begun, github):
    send(begun, first_group(), second_group())
    github.fail(f"POST {COMMENTS}", applied=True)
    send(begun, complete())

    run = the_run(workflow)
    assert len(marks(github, workflow, journals.PR_OPENED)) == 1
    assert journals.PR_OPENED in run.milestones and run.unreported == []


def test_a_pull_request_whose_creation_is_uncertain_stops_and_a_resume_opens_it_once(
        workflow, begun, github, requester, tick):
    send(begun, first_group(), second_group())
    github.fail(f"POST {PULLS}", status=502)
    [(status, _)] = send(begun, complete())

    assert status == 409 and stopped_at(workflow) == ("pull_request", "unconfirmed")
    assert github.open_pulls() == [] and marks(github, workflow, journals.PR_OPENED) == []
    launched, commits = len(begun.launched), github.history(BRANCH)

    resume(workflow, requester, tick)

    run = the_run(workflow)
    assert run.state == WATCHING and len(github.open_pulls()) == 1
    assert run.pr["observed_head_sha"] == github.branches[BRANCH]
    # Nothing that was done is done again: no new job, no new commit, one comment of each kind.
    assert len(begun.launched) == launched and github.history(BRANCH) == commits
    assert len(marks(github, workflow, journals.START)) == 1
    assert len(marks(github, workflow, journals.PR_OPENED)) == 1


def test_a_pull_request_that_could_not_be_opened_yet_is_opened_by_the_scheduled_function(
        workflow, begun, github, tick, clock):
    send(begun, first_group(), second_group())
    github.fail(f"GET {PULLS}", status=503)  # GitHub cannot say which pull requests exist
    [(status, answer)] = send(begun, complete())

    # All of the work is pushed, and that is acknowledged. Review is not open yet, and nothing says it is.
    assert status == 200 and answer["ack"]["sha"] == github.branches[BRANCH]
    run = the_run(workflow)
    assert run.state == IMPLEMENTING and run.pr is None and github.open_pulls() == []

    clock.advance(1)
    tick()
    assert the_run(workflow).state == WATCHING and len(github.open_pulls()) == 1
    assert len(marks(github, workflow, journals.PR_OPENED)) == 1


# --- results sent again, or out of turn ------------------------------------------------


def test_the_same_result_sent_twice_is_published_once_and_acknowledged_the_same(workflow, begun, github):
    main = github.branches["main"]
    [(_, first)] = send(begun, first_group())
    [(status, again)] = send(begun, first_group(expected_parent=main))

    assert status == 200 and again["ack"] == first["ack"]
    assert len(github.history(BRANCH)) == 1 and len(the_run(workflow).commits) == 1
    assert made(github, "POST", COMMITS) == 1


def test_a_unit_sent_without_the_last_acknowledgement_is_not_published(workflow, begun, github):
    main = github.branches["main"]
    send(begun, first_group())
    # The runner did not take the acknowledgement's commit as its parent: it built on what was there before.
    [(status, _)] = send(begun, second_group(expected_parent=main))

    assert status == 409 and stopped_at(workflow) == ("checkpoint", "stale_parent")
    assert len(github.history(BRANCH)) == 1 and github.open_pulls() == []


def test_nothing_is_taken_from_a_job_that_is_over(workflow, begun, github):
    send(begun, first_group(), second_group(), complete())
    writes = github.writes()
    [(status, answer)] = send(begun, complete())

    assert (status, answer) == (409, {"error": "finished"})
    assert github.writes() == writes and len(github.open_pulls()) == 1


def test_ticks_after_review_opened_repeat_nothing(workflow, begun, github, tick, clock):
    send(begun, first_group(), second_group(), complete())
    commits = github.history(BRANCH)
    for _ in range(3):
        clock.advance(900)
        tick()

    assert github.history(BRANCH) == commits and len(github.open_pulls()) == 1
    assert len(marks(github, workflow, journals.START)) == 1
    assert len(marks(github, workflow, journals.PR_OPENED)) == 1
    assert made(github, "POST", PULLS) == 1


# --- a worker that lost the run ----------------------------------------------------------


def test_a_worker_that_no_longer_holds_the_run_moves_no_branch(workflow, begun, github, monkeypatch, clock):
    holds = workflow.store.holds
    monkeypatch.setattr(workflow.store, "holds", lambda run: False)
    [(status, answer)] = send(begun, first_group())

    # Another worker has the run. This one writes nothing a person could see and stops nothing.
    assert (status, answer) == (423, {"error": "busy"})
    assert made(github, "PATCH", REFS) == 0 and github.history(BRANCH) == []
    assert the_run(workflow).state == IMPLEMENTING

    monkeypatch.setattr(workflow.store, "holds", holds)
    clock.advance(LEASE_SECONDS + 1)
    [(status, answer)] = send(begun, first_group())
    assert status == 200 and answer["ack"]["sha"] == github.branches[BRANCH]
    # What was prepared is finished, not made a second time.
    assert made(github, "POST", COMMITS) == 1 and made(github, "PATCH", REFS) == 1
    assert len(github.history(BRANCH)) == 1 and len(the_run(workflow).commits) == 1


def test_the_runner_of_a_job_that_was_replaced_can_publish_nothing(workflow, begun, github, requester, tick):
    send(begun, first_group())
    old = begun.launched[-1]
    github.fail(f"PATCH {REFS}", status=403)
    send(begun, second_group())
    resume(workflow, requester, tick)
    assert len(begun.launched) == 2 and begun.invoke()[0] == 200

    [(status, answer)] = send(begun, second_group(token=old))
    assert (status, answer) == (409, {"error": "wrong_job"})
    assert len(github.history(BRANCH)) == 1


# --- a branch or a pull request that is not as the workflow left it ----------------------------


def test_a_branch_someone_else_moved_is_not_written_to(workflow, begun, github):
    send(begun, first_group())
    theirs = github.push(BRANCH, {"src/other.py": "X = 1\n"}, author="a-person")
    writes = github.writes()
    [(status, _)] = send(begun, second_group())

    assert status == 409 and stopped_at(workflow) == ("branch", "diverged")
    assert github.branches[BRANCH] == theirs and github.writes() == writes
    assert github.open_pulls() == []


def test_a_branch_moved_before_review_opens_gets_no_pull_request(workflow, begun, github):
    send(begun, first_group(), second_group())
    github.push(BRANCH, {"src/other.py": "X = 1\n"}, author="a-person")
    [(status, _)] = send(begun, complete())

    assert status == 409 and stopped_at(workflow) == ("branch", "diverged")
    assert github.open_pulls() == [] and marks(github, workflow, journals.PR_OPENED) == []


def test_a_pull_request_someone_else_opened_from_the_branch_is_not_adopted(workflow, begun, github):
    send(begun, first_group(), second_group())
    github.add_pull(77, head=BRANCH, user="a-person")
    [(status, _)] = send(begun, complete())

    assert status == 409 and stopped_at(workflow) == ("pull_request", "not_owned")
    assert the_run(workflow).pr is None and made(github, "POST", PULLS) == 0
    assert marks(github, workflow, journals.PR_OPENED) == []


# --- paths the workflow must not write ---------------------------------------------------------


@pytest.mark.parametrize("path, text, reason", [
    (".github/workflows/ci.yml", "on: push\n", "workflow_file"),
    (".github/workflows/ci.yml", None, "workflow_file"),            # nor removed
    (".GitHub/Workflows/ci.yml", "on: push\n", "workflow_file"),
    (".git/config", "[core]\n", "forbidden_path"),
    ("vendor/.git/hooks/pre-commit", "#!/bin/sh\n", "forbidden_path"),
    ("../outside.py", "X = 1\n", "forbidden_path"),
    ("src/../../outside.py", "X = 1\n", "forbidden_path"),
    ("/etc/passwd", "root\n", "forbidden_path"),
    ("src//cart.py", "X = 1\n", "forbidden_path"),
    ("src/./cart.py", "X = 1\n", "forbidden_path"),
    ("src\\cart.py", "X = 1\n", "forbidden_path"),
    ("src/cart.py/", "X = 1\n", "forbidden_path"),
    ("infra/main.tf", "resource {}\n", "protected_path"),
    ("CODEOWNERS", "* @someone\n", "protected_path"),
])
def test_a_change_to_a_path_outside_what_is_allowed_publishes_none_of_the_unit(workflow, begun, github, path, text,
                                                                              reason):
    workflow.protected = ("infra/", "CODEOWNERS")  # what this deployment adds to what is never written
    writes = github.writes()
    [(status, answer)] = send(begun, checkpoint(["T001"], {
        path: text, "src/cart.py": "TOTAL = 1\n", TASKS_MD: marked("T001")}))

    assert status == 409 and answer["blocker"]["reason"] == reason
    assert stopped_at(workflow) == ("checkpoint", reason)
    assert github.writes() == writes  # not even the unit's other files
    assert github.history(BRANCH) == []


def test_a_path_that_only_begins_like_a_protected_one_is_allowed(workflow, begun, github):
    workflow.protected = ("infra/", "CODEOWNERS")
    [(status, _)] = send(begun, checkpoint(["T001"], {
        "infrastructure.md": "# Notes\n", "docs/CODEOWNERS.md": "# Who\n", ".github/ISSUE_TEMPLATE.md": "# Hi\n",
        TASKS_MD: marked("T001")}))
    assert status == 200 and len(github.history(BRANCH)) == 1


def test_changes_that_are_not_the_ones_the_result_names_are_refused(workflow, begun, github):
    [(status, answer)] = send(begun, first_group(uploaded=b'{"version": 1, "changes": []}'))

    assert (status, answer) == (400, {"error": "artifact_digest_mismatch"})
    assert github.history(BRANCH) == [] and the_run(workflow).state == IMPLEMENTING


def entry(path, text="x\n"):
    import base64
    return {"path": path, "content": base64.b64encode(text.encode()).decode()}


@pytest.mark.parametrize("data", [
    b"not json", b"[]", b"{}", json.dumps({"version": 2, "changes": []}).encode(),
    json.dumps({"version": 1, "changes": {}}).encode(),
    json.dumps({"version": 1, "changes": ["src/cart.py"]}).encode(),
    json.dumps({"version": 1, "changes": [{"path": 7, "content": ""}]}).encode(),
    json.dumps({"version": 1, "changes": [{"path": "a.py", "content": "%%% not base64 %%%"}]}).encode(),
    json.dumps({"version": 1, "changes": [{"path": "a.py"}]}).encode(),
    json.dumps({"version": 1, "changes": [{"path": "a.py", "delete": "yes"}]}).encode(),
    json.dumps({"version": 1, "changes": [{**entry("a.py"), "delete": True}]}).encode(),
    json.dumps({"version": 1, "changes": [{**entry("a.py"), "mode": "100755"}]}).encode(),
    json.dumps({"version": 1, "changes": [entry("a.py"), entry("a.py", "y\n")]}).encode(),
])
def test_proposed_changes_that_are_not_of_the_form_are_not_read_as_changes(data):
    from common.spec_implementation import checkpoints
    with pytest.raises(Blocked) as refused:
        checkpoints.read(data)
    assert (refused.value.step, refused.value.reason) == ("checkpoint", "bad_artifact")


def test_more_files_than_one_unit_may_hold_is_refused():
    from common.spec_implementation import checkpoints
    many = json.dumps({"version": 1, "changes": [entry(f"src/f{n}.py") for n in range(checkpoints.MAX_FILES + 1)]})
    with pytest.raises(Blocked) as refused:
        checkpoints.read(many.encode())
    assert refused.value.reason == "too_many_files"


def test_changes_are_read_as_bytes_to_write_and_files_to_remove():
    from common.spec_implementation import checkpoints
    data = json.dumps({"version": 1, "changes": [entry("src/a.py", "A = 1\n"), {"path": "old.py", "delete": True}]})
    assert checkpoints.read(data.encode()) == {"src/a.py": b"A = 1\n", "old.py": None}
    assert [checkpoints.refused(path, ("infra/",)) for path in ("src/a.py", "infra/x.tf", ".github/workflows/x.yml")] \
        == [None, "protected_path", "workflow_file"]


def test_the_commits_and_the_pull_request_are_the_app_s_own(workflow, begun, github):
    send(begun, first_group(), second_group(), complete())
    assert {github.commits[commit]["author"] for commit in github.history(BRANCH)} == {BOT}
    assert [pull["user"] for pull in github.open_pulls()] == [BOT]
