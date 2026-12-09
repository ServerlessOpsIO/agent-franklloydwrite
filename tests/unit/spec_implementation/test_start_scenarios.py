"""Resolving the target, the two Plan checks, and the boundary with the runner.

SC-001 and SC-002: both entries resolve to the same work, only a Plan with both
checks passing starts unaided, and every missing or unreadable item is given a
reason before the requester is asked anything.
"""

import pytest

from common.spec_implementation import AWAITING_CONSENT, BLOCKED, IMPLEMENTING
from common.spec_implementation import evidence as evidences
from common.spec_implementation import github as transport
from common.spec_implementation import jobs, resolve
from conftest import (BRANCH, ISSUE, ISSUE_REQUEST, ORG, OVERRIDE, PLAN_PULL, REPO, RESUME, SKILL_PATH, SLUG,
                      SPEC, SPEC_DIR, SPEC_REQUEST, blocked, checkpoint)

SPEC_MD = f"{SPEC_DIR}/spec.md"


@pytest.fixture
def hub(app):
    return transport.GitHub(app, REPO)


def the_run(workflow):
    return workflow.store.load(1001, SPEC_DIR)


def resolved(hub, text):
    return resolve.resolve(hub, resolve.parse(text))


def unresolved(hub, text):
    with pytest.raises(resolve.Unresolved) as failed:
        resolved(hub, text)
    return failed.value.reason


# --- resolving ----------------------------------------------------------------


@pytest.mark.parametrize("text", [ISSUE_REQUEST, SPEC_REQUEST])
def test_both_entries_resolve_to_the_same_work(hub, github, text):
    target = resolved(hub, text)
    spec, issue = target.spec, target.issue
    assert (spec.repository_id, spec.repository_slug, spec.spec_dir, spec.basename) == (1001, SLUG, SPEC_DIR, SPEC)
    assert spec.main_sha == github.branches["main"] and spec.related_issue == ISSUE
    assert (issue.repository_id, issue.issue_id, issue.issue_number) == (1001, 5000 + ISSUE, ISSUE)
    assert issue.issue_url == f"https://github.com/{SLUG}/issues/{ISSUE}"
    assert (issue.native_type, issue.normalized_type) == ("Feature", "feature")
    assert issue.spec_references == [SPEC_DIR] and issue.linked_pr_ids == [PLAN_PULL]


@pytest.mark.parametrize("text", [ISSUE_REQUEST, SPEC_REQUEST])
@pytest.mark.parametrize("direction", ["issue names the spec", "spec names the issue"])
def test_a_reference_in_either_direction_is_enough(hub, github, text, direction):
    if direction == "issue names the spec":
        github.push("main", {SPEC_MD: "# Checkout flow\n"})
    else:
        github.issues[ISSUE]["body"] = f"Build the checkout.\n\nPlan: https://github.com/{SLUG}/pull/{PLAN_PULL}\n"
    target = resolved(hub, text)
    assert (target.spec.spec_dir, target.issue.issue_number) == (SPEC_DIR, ISSUE)


def test_a_reference_can_be_a_link_or_sit_in_a_comment(hub, github):
    github.issues[ISSUE]["body"] = "Build the checkout."
    github.push("main", {SPEC_MD: "# Checkout flow\n"})
    github.add_comment(ISSUE, f"The spec is at https://github.com/{SLUG}/tree/main/{SPEC_DIR}/spec.md")
    assert resolved(hub, ISSUE_REQUEST).spec.spec_dir == SPEC_DIR
    assert resolved(hub, SPEC_REQUEST).issue.issue_number == ISSUE


def test_what_is_only_mentioned_in_passing_establishes_nothing(hub, github):
    github.issues[ISSUE]["body"] = "Build the checkout."
    github.push("main", {SPEC_MD: f"# Checkout flow\n\nSee also #{ISSUE} and #12 for background.\n"})
    github.add_issue(12, body="An unrelated issue that talks about the checkout flow.")
    github.add_comment(ISSUE, f"Other repositories have https://github.com/AnotherOrg/shop/tree/main/{SPEC_DIR}")
    assert unresolved(hub, SPEC_REQUEST) == "no_related_issue"
    assert unresolved(hub, ISSUE_REQUEST) == "no_spec_reference"


@pytest.mark.parametrize("text", [ISSUE_REQUEST, SPEC_REQUEST])
def test_references_that_disagree_are_a_conflict(hub, github, text):
    github.add_issue(12, body=f"Also about {SPEC_DIR}.")
    assert unresolved(hub, text) == "conflicting_issues"


@pytest.mark.parametrize("text", [ISSUE_REQUEST, SPEC_REQUEST])
def test_a_spec_that_names_another_issue_is_a_conflict(hub, github, text):
    github.add_issue(12, body="Something else.")
    github.push("main", {SPEC_MD: "# Checkout flow\n\n**Related Issue**: #12\n"})
    assert unresolved(hub, text) == "conflicting_issues"


@pytest.mark.parametrize("text", [ISSUE_REQUEST, SPEC_REQUEST])
def test_an_issue_that_names_two_specs_is_a_conflict(hub, github, text):
    github.push("main", {"specs/returns/spec.md": "# Returns\n"})
    github.add_comment(ISSUE, "This also covers specs/returns.")
    assert unresolved(hub, text) == "conflicting_specs"


def test_another_spec_that_claims_the_issue_is_a_conflict(hub, github):
    github.push("main", {"specs/returns/spec.md": f"# Returns\n\nRelated Issue: #{ISSUE}\n"})
    assert unresolved(hub, ISSUE_REQUEST) == "conflicting_specs"


@pytest.mark.parametrize("text, reason", [
    (f"sdd-implement https://github.com/{SLUG}/issues/999", "issue_not_found"),
    (f"sdd-implement https://github.com/{SLUG}/issues/{PLAN_PULL}", "not_an_issue"),
    (f"sdd-implement {SLUG}:specs/nothing-here", "spec_not_found"),
])
def test_a_target_that_is_not_there_is_named(hub, text, reason):
    assert unresolved(hub, text) == reason


@pytest.mark.parametrize("failing", [
    f"/repos/{SLUG}/issues?", f"/repos/{SLUG}/issues/comments", f"/repos/{SLUG}/issues/{ISSUE}/comments",
    f"/repos/{SLUG}/git/ref/heads/main", f"/contents/{SPEC_DIR}/spec.md", f"/repos/{SLUG}/issues/{ISSUE}/timeline",
    "page=2",
])
@pytest.mark.parametrize("text", [ISSUE_REQUEST, SPEC_REQUEST])
def test_a_discovery_that_could_not_be_finished_establishes_nothing(hub, github, text, failing):
    for number in range(100, 230):
        github.add_issue(number, body="")  # enough issues that the walk has a second page
    github.fail(on=failing, status=503, times=50)
    assert unresolved(hub, text) == "unavailable"


@pytest.mark.parametrize("native, reason", [(None, "no_issue_type"), ("???", "invalid_issue_type"),
                                           ("---", "invalid_issue_type")])
def test_an_issue_without_a_usable_native_type_is_not_resolved(hub, github, native, reason):
    github.issues[ISSUE]["type"] = {"name": native} if native else None
    assert unresolved(hub, ISSUE_REQUEST) == reason


@pytest.mark.parametrize("native, segment", [
    ("Feature", "feature"), ("Bug", "bug"), ("Feature Request", "feature-request"),
    ("Tech  Debt / Chore", "tech-debt-chore"), ("  Task_item ", "task-item"),
])
def test_the_native_type_becomes_the_branch_s_first_part(workflow, requester, github, native, segment):
    github.issues[ISSUE]["type"] = {"name": native}
    outcome = workflow.handle(ISSUE_REQUEST, requester)
    assert outcome.detail["branch"] == f"{segment}/{SPEC}"


def test_a_label_is_not_a_type(hub, github):
    github.issues[ISSUE]["type"] = None
    github.issues[ISSUE]["labels"] = [{"name": "feature"}]
    assert unresolved(hub, ISSUE_REQUEST) == "no_issue_type"


def test_an_unresolved_target_stops_without_an_invitation_to_override(workflow, requester, github, tick):
    github.add_issue(12, body=f"Also about {SPEC_DIR}.")
    outcome = workflow.handle(ISSUE_REQUEST, requester)
    assert outcome.code == "unresolved" and outcome.detail["reason"] == "conflicting_issues"
    assert outcome.detail["issues"] == [ISSUE, 12]
    assert "#12" in outcome.text and "Proceed with" not in outcome.text
    assert workflow.handle(OVERRIDE, requester).code == "not_outstanding"
    tick()
    assert the_run(workflow) is None and github.writes() == [] and workflow.runner.launched == []


# --- the two Plan checks ------------------------------------------------------


def break_merge(github):
    github.pulls[PLAN_PULL].update(merged=False, state="open")


def break_tasks(github):
    github.push("main", {f"{SPEC_DIR}/tasks.md": None}, message="no tasks")


@pytest.mark.parametrize("merge_passes", [True, False])
@pytest.mark.parametrize("tasks_pass", [True, False])
def test_only_both_checks_passing_starts_without_being_asked(workflow, requester, github, tick, merge_passes,
                                                             tasks_pass):
    if not merge_passes:
        break_merge(github)
    if not tasks_pass:
        break_tasks(github)
    outcome = workflow.handle(SPEC_REQUEST, requester)
    tick()
    if merge_passes and tasks_pass:
        assert outcome.code == "queued" and the_run(workflow).state == IMPLEMENTING
        return
    assert outcome.code == "awaiting_consent" and the_run(workflow).state == AWAITING_CONSENT
    expected = ([] if merge_passes else [{"check": "merged_plan_pull", "result": "fail", "reason": "not_merged"}]) + \
               ([] if tasks_pass else [{"check": "tasks_on_main", "result": "fail", "reason": "tasks_missing"}])
    assert outcome.detail["plan"] == expected  # each failed check, with its own reason
    assert ("is not merged" in outcome.text) == (not merge_passes)
    assert ("tasks.md` is not on `main`" in outcome.text) == (not tasks_pass)
    assert github.writes() == [] and workflow.runner.launched == []


def test_each_check_is_made_even_when_the_other_fails(hub, github, clock):
    break_merge(github)
    break_tasks(github)
    found = evidences.probe(hub, resolved(hub, SPEC_REQUEST), clock())
    assert (found["merge_result"], found["tasks_result"]) == ("fail", "fail")
    assert found["reason_codes"] == {"merge": "not_merged", "tasks": "tasks_missing"}
    assert not evidences.verified(found)


def test_a_passing_plan_records_what_proved_it(hub, github, clock):
    found = evidences.probe(hub, resolved(hub, ISSUE_REQUEST), clock())
    assert evidences.verified(found)
    assert (found["merge_result"], found["tasks_result"]) == ("pass", "pass")
    assert found["pr_id"] == 7000 + PLAN_PULL and found["head_ref"] == f"plan/{SPEC}"
    assert found["merge_metadata"] == {"number": PLAN_PULL, "merged_at": "2026-12-01T00:00:00Z",
                                       "merge_commit_sha": None}
    assert found["main_sha"] == github.branches["main"] and found["tasks_path"] == f"{SPEC_DIR}/tasks.md"
    assert found["observed_at"] == clock() and found["planned_task_ids"] == ["T001", "T002", "T003"]
    assert found["reason_codes"] == {"merge": None, "tasks": None} and found["warning_revision"]


@pytest.mark.parametrize("failing, check", [
    (f"GET /repos/{SLUG}/pulls/{PLAN_PULL}", "merged_plan_pull"),
    (f"/contents/{SPEC_DIR}/tasks.md", "tasks_on_main"),
])
def test_a_check_that_could_not_be_read_is_unavailable_not_failed_and_not_passed(
        workflow, requester, github, tick, failing, check):
    github.fail(on=failing, status=503, times=50)
    outcome = workflow.handle(ISSUE_REQUEST, requester)
    assert outcome.code == "awaiting_consent"
    assert outcome.detail["plan"] == [{"check": check, "result": "unavailable", "reason": "unreadable"}]
    assert "could not be read" in outcome.text
    tick()
    assert github.writes() == [] and workflow.runner.launched == []


@pytest.mark.parametrize("change, reason", [
    (lambda hub: hub.pulls[PLAN_PULL].update(merged=False, state="closed"), "not_merged"),
    (lambda hub: hub.pulls[PLAN_PULL].update(head="plan/another-spec"), "wrong_head"),
    (lambda hub: hub.pulls[PLAN_PULL].update(head=f"feature/{SPEC}"), "wrong_head"),
    (lambda hub: hub.pulls[PLAN_PULL].update(head_repo_id=2002), "wrong_repository"),
    (lambda hub: hub.pulls[PLAN_PULL].update(base="release"), "wrong_base"),
    (lambda hub: hub.issues[ISSUE].update(body=f"Spec: {SPEC_DIR}\nPlan: https://github.com/{SLUG}/pull/404"),
     "no_linked_pull"),
    (lambda hub: hub.issues[ISSUE].update(
        body=f"Spec: {SPEC_DIR}\nPlan: https://github.com/AnotherOrg/shop/pull/{PLAN_PULL}"), "no_linked_pull"),
])
def test_a_linked_pull_request_is_checked_and_not_taken_at_its_word(hub, github, clock, change, reason):
    change(github)
    found = evidences.probe(hub, resolved(hub, SPEC_REQUEST), clock())
    assert (found["merge_result"], found["reason_codes"]["merge"]) == ("fail", reason)
    assert found["tasks_result"] == "pass" and found["pr_id"] is None


def test_a_merged_pull_request_from_a_like_named_branch_alone_proves_nothing(hub, github, clock):
    # A branch called plan/<spec> exists and was merged, but the issue does not link it.
    github.issues[ISSUE]["body"] = f"Spec: {SPEC_DIR}"
    found = evidences.probe(hub, resolved(hub, SPEC_REQUEST), clock())
    assert found["merge_result"] == "fail" and found["reason_codes"]["merge"] == "no_linked_pull"


def test_github_s_own_record_of_the_link_counts_without_a_link_in_the_text(hub, github, clock):
    github.issues[ISSUE]["body"] = f"Spec: {SPEC_DIR}"
    github.link(ISSUE, PLAN_PULL)
    assert evidences.verified(evidences.probe(hub, resolved(hub, SPEC_REQUEST), clock()))


def test_tasks_that_exist_only_off_main_do_not_count(hub, github, clock):
    break_tasks(github)
    github.push(f"plan/{SPEC}", {f"{SPEC_DIR}/tasks.md": "- [ ] T001 a task\n"})
    found = evidences.probe(hub, resolved(hub, SPEC_REQUEST), clock())
    assert (found["tasks_result"], found["reason_codes"]["tasks"]) == ("fail", "tasks_missing")
    assert found["planned_task_ids"] == []


def test_tasks_are_read_at_the_commit_that_was_pinned(hub, github, clock):
    target = resolved(hub, SPEC_REQUEST)
    break_tasks(github)  # main moves on after the target was resolved
    found = evidences.probe(hub, target, clock())
    assert found["tasks_result"] == "pass" and found["main_sha"] == target.spec.main_sha != github.branches["main"]


# --- the boundary with the runner ---------------------------------------------


def started(workflow, requester, tick):
    assert workflow.handle(ISSUE_REQUEST, requester).code == "queued"
    tick()
    return the_run(workflow)


def test_without_the_command_in_the_pinned_checkout_nothing_is_begun(workflow, requester, github, tick, notices):
    github.push("main", {SKILL_PATH: None, ".claude/skills/speckit-implement/SKILL.md": "---\nname: speckit-implement\n---\n"})
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    run = the_run(workflow)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("skill", "missing_command")
    assert github.writes() == [] and workflow.runner.launched == []  # a like-named skill is not a substitute
    assert notices.codes() == ["blocked"]


def test_the_runner_is_given_the_pinned_checkout_and_no_credential(workflow, requester, github, tick, artifacts):
    run = started(workflow, requester, tick)
    job = workflow.runner.job()
    assert job["checkout_sha"] == run.main_sha and job["expected_parent"] == run.main_sha
    assert (job["run_id"], job["generation"], job["spec_dir"]) == (run.run_id, run.generation, SPEC_DIR)
    assert job["planned_task_ids"] == ["T001", "T002", "T003"]
    assert artifacts.objects[run.job["checkout_key"]][:2] == b"\x1f\x8b"  # the checkout waits for it, as an archive
    shown = repr(job) + repr(workflow.runner.launched)
    for never in ("ghs_", "PRIVATE KEY", "broker-secret", "arn:secret"):
        assert never not in shown


def test_a_job_that_was_accepted_and_never_started_the_command_is_not_a_start(workflow, requester, tick, notices, clock):
    run = started(workflow, requester, tick)
    assert run.state == IMPLEMENTING and run.invocations == [] and notices.codes() == []
    clock.advance(jobs.JOB_SECONDS + 1)
    tick()
    run = the_run(workflow)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("invoke", "runner_timeout")
    assert run.invocations == [] and notices.codes() == ["blocked"]
    assert notices.sent[0][2]["confirmed"] == ["branch", "start_comment"]


def test_work_reported_without_starting_the_command_is_refused(workflow, requester, tick):
    started(workflow, requester, tick)
    workflow.runner.will(checkpoint(["T001"], {"src/cart.py": "TOTAL = 1\n"}))
    assert workflow.runner.step() == (400, {"error": "not_invoked"})
    assert the_run(workflow).state == IMPLEMENTING and the_run(workflow).commits == []


def test_the_command_s_own_refusal_is_reported_as_its_blocker(workflow, requester, github, tick, notices):
    github.issues[ISSUE]["body"] = f"Spec: {SPEC_DIR}"
    break_tasks(github)
    workflow.handle(ISSUE_REQUEST, requester)
    assert workflow.handle(OVERRIDE, requester).code == "queued"
    tick()
    assert the_run(workflow).planned_task_ids == []  # there was no baseline to take
    workflow.runner.invoke()
    workflow.runner.will(blocked("prerequisites", "tasks_missing"))
    assert workflow.runner.step()[0] == 200
    run = the_run(workflow)
    assert run.state == BLOCKED and run.blocker["step"] == "prerequisites" and run.blocker["reason"] == "tasks_missing"
    assert run.blocker["source"] == "skill"
    assert notices.codes() == ["started", "blocked"]
    assert run.plan_evidence["tasks_result"] == "fail"  # the override never made the Plan verified
    assert github.open_pulls() == []


def test_a_result_from_a_job_that_was_replaced_changes_nothing(workflow, requester, github, tick):
    started(workflow, requester, tick)
    old = workflow.runner.launched[-1]
    workflow.runner.invoke()
    workflow.runner.will(blocked("validate", "tests_failed"))
    workflow.runner.step()
    workflow.handle(ISSUE_REQUEST, requester)
    workflow.handle(RESUME, requester)
    tick()
    assert the_run(workflow).state == IMPLEMENTING and len(workflow.runner.launched) == 2
    before = the_run(workflow).version
    workflow.runner.will(blocked("validate", "still_failing", token=old))
    assert workflow.runner.step() == (409, {"error": "wrong_job"})
    assert the_run(workflow).state == IMPLEMENTING and the_run(workflow).version == before


def test_a_runner_s_second_report_of_a_blocker_is_not_a_second_notice(workflow, requester, tick, notices):
    started(workflow, requester, tick)
    workflow.runner.invoke()
    workflow.runner.will(blocked("validate", "tests_failed"), blocked("validate", "tests_failed"))
    assert workflow.runner.step()[0] == 200
    assert workflow.runner.step() == (409, {"error": "finished"})
    assert notices.codes() == ["started", "blocked"]
