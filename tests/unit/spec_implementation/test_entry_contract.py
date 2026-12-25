"""The request, the two consents and the start: what a caller sees, and what is done for it.

FR-001 to FR-006, FR-012 and FR-013 of spec 002. How a request names its
issue is spec 004's: one GitHub issue, and never a spec. Which repositories
there are to work in is spec 007's: those the app is installed on.
"""

import pytest

from common.spec_implementation import AWAITING_CONSENT, BLOCKED, IMPLEMENTING, QUEUED
from common.spec_implementation import journal as journals
from common.spec_implementation import resolve
from conftest import (BOT, BRANCH, ISSUE, ISSUE_REQUEST, ISSUE_URL, ORG, OVERRIDE, PLAN_PULL, REPO, REQUESTER, RESUME,
                      SHORT_REQUEST, SKILL_PATH, SLUG, SPEC, SPEC_DIR, SPEC_REQUEST, WORK_REQUEST, blocked, taken)


def the_run(workflow):
    return workflow.store.load(1001, SPEC_DIR)


def unverify(github):
    """Leave the issue with no link to the Plan's pull request."""
    github.issues[ISSUE]["body"] = f"Build the checkout.\n\nSpec: {SPEC_DIR}\n"


def start(workflow, tick, requester, text=ISSUE_REQUEST):
    outcome = workflow.handle(text, requester)
    assert outcome.code == "queued", outcome
    tick()
    return the_run(workflow)


# --- what a request names -----------------------------------------------------


def nothing_was_begun(workflow, github, tick):
    """Nothing was asked of GitHub or of the app, and nothing is there for the schedule to start."""
    assert github.calls == [] and github.token_requests == []
    assert the_run(workflow) is None and workflow.store.table.items == {}
    tick()
    assert github.calls == [] and workflow.runner.launched == []


@pytest.mark.parametrize("text", [ISSUE_REQUEST, WORK_REQUEST, SHORT_REQUEST, f"  sdd-implement {SLUG}#{ISSUE}  "])
def test_a_request_is_read_as_the_one_issue_it_names(text):
    request = resolve.parse(text)
    assert (request.owner, request.repo, request.issue_number, request.spec_dir) == (ORG, REPO, ISSUE, None)


@pytest.mark.parametrize("text", [
    "sdd-implement",
    "Please work on",
    "Please work on the checkout flow",
    f"sdd-implement #{ISSUE}",
    # A spec, by its path or as it was once asked for, is not an issue.
    SPEC_REQUEST,
    f"Please work on {SLUG}:{SPEC_DIR}",
    f"sdd-implement {SPEC_DIR}",
    f"Please work on {SPEC_DIR}/spec.md",
    f"Please work on https://github.com/{SLUG}/tree/main/{SPEC_DIR}",
    f"sdd-implement {SLUG}@a-branch:{SPEC_DIR}",
    # A destination that is not an issue, whatever is beside it or shown for it.
    f"sdd-implement https://github.com/{SLUG}/pull/{ISSUE}",
    f"sdd-implement https://github.com/{SLUG}/issues/{ISSUE}/extra",
    f"sdd-implement https://github.com/{SLUG}/issues/0",
    f"sdd-implement http://github.com/{SLUG}/issues/{ISSUE}",
    f"sdd-implement https://github.com.evil.test/{SLUG}/issues/{ISSUE}",
    f"sdd-implement https://gitlab.com/{SLUG}/issues/{ISSUE}",
    f"Please work on <https://github.com/{SLUG}/pull/{ISSUE}|{SLUG}#{ISSUE}>",
    f"Please work on <https://github.com/{SLUG}|{ISSUE_URL}>",
])
def test_a_request_without_an_issue_is_asked_for_one_and_nothing_is_fetched(workflow, requester, github, tick, text):
    outcome = workflow.handle(text, requester)
    assert outcome.code == "missing_issue"
    assert "GitHub issue" in outcome.text and "specs/" not in outcome.text
    nothing_was_begun(workflow, github, tick)


@pytest.mark.parametrize("text", [
    f"Please work on {ISSUE_URL} and https://github.com/{SLUG}/issues/12",
    f"Please work on {SLUG}#{ISSUE} or {SLUG}#12",
    f"sdd-implement {ISSUE_URL} https://github.com/{SLUG}/issues/404",   # one that would not open
    f"Please work on {ISSUE_URL} or {ORG}/another#3",                    # one this deployment does not work in
    f"Please work on AnotherOrg/thing#1 or {ORG}/another#3",             # neither of them
    f"Please work on <{ISSUE_URL}|{SLUG}#12> and <https://github.com/{SLUG}/issues/12|{SLUG}#{ISSUE}>",
])
def test_more_than_one_issue_is_asked_about_before_any_of_them_is_looked_at(workflow, requester, github, tick, text):
    github.add_issue(12, body="Another issue.")
    outcome = workflow.handle(text, requester)
    assert outcome.code == "ambiguous_issue"
    assert "one" in outcome.text and "#12" not in outcome.text  # no issue is named back, or guessed at
    nothing_was_begun(workflow, github, tick)
    # Nothing waits for an answer: only a new request that names one issue is acted on.
    assert workflow.handle("the first one", requester) is None
    assert workflow.handle(f"{SLUG}#{ISSUE}", requester) is None
    nothing_was_begun(workflow, github, tick)


def test_a_spec_beside_the_issue_is_not_read_and_the_issue_s_own_spec_is_used(workflow, requester, github):
    github.push("main", {"specs/returns/spec.md": "# Returns\n", "specs/returns/tasks.md": "- [ ] T001 a task\n"})
    outcome = workflow.handle(
        f"Please work on {ISSUE_URL} using {SLUG}:specs/returns (specs/returns/spec.md)", requester)
    assert outcome.code == "queued" and outcome.detail["spec"] == f"{SLUG}:{SPEC_DIR}"
    assert the_run(workflow).issue_number == ISSUE
    assert workflow.store.load(1001, "specs/returns") is None


def test_text_that_is_not_for_the_workflow_is_left_to_the_conversation(workflow, requester, github):
    for text in ("what does sdd-implement do?", "please implement the checkout", "ok", "yes, proceed", "",
                 ISSUE_URL, f"{SLUG}#{ISSUE}", f"Can you please work on {ISSUE_URL}?"):
        assert workflow.handle(text, requester) is None
    assert github.calls == []


@pytest.mark.parametrize("slug, number", [(f"{ORG}/another", 3), (f"AnotherOrg/{REPO}", ISSUE)])
def test_a_repository_without_the_app_is_an_issue_that_does_not_open_and_nothing_else_is_tried(
        workflow, requester, github, tick, slug, number):
    outcome = workflow.handle(f"sdd-implement https://github.com/{slug}/issues/{number}", requester)
    assert outcome.code == "issue_not_opened" and outcome.detail == {"issue": number, "temporary": False}
    # The app is asked for on that one repository, and that is all: no look without it, and no token.
    assert github.asked() == [] or github.asked() == [f"GET /repos/{slug}/installation"]
    assert github.token_requests == [] and workflow.store.table.items == {}
    tick()
    assert workflow.runner.launched == [] and github.writes() == []


def test_no_setting_says_where_the_workflow_works(workflow, requester, monkeypatch):
    monkeypatch.setenv("SPEC_IMPLEMENTATION_REPOSITORIES", "SomeoneElse/entirely")
    monkeypatch.setenv("SPEC_IMPLEMENTATION_PRINCIPALS", '{"slack:T9:U9": 1}')
    monkeypatch.setenv("GITHUB_ORG", "SomeoneElse")
    assert workflow.handle(ISSUE_REQUEST, requester).code == "queued"
    assert the_run(workflow).repository == SLUG


# --- a verified Plan starts ---------------------------------------------------


@pytest.mark.parametrize("text", [ISSUE_REQUEST, WORK_REQUEST, SHORT_REQUEST, f"Please work on <{ISSUE_URL}|it>"])
def test_a_verified_request_is_queued_without_touching_github_and_says_so(workflow, requester, github, text):
    outcome = workflow.handle(text, requester)
    assert outcome.code == "queued"
    assert outcome.detail == {"spec": f"{SLUG}:{SPEC_DIR}", "branch": BRANCH, "issue": ISSUE, "plan_verified": True}
    assert "queued" in outcome.text and "started" not in outcome.text and "complete" not in outcome.text
    # It is a place in the queue and no more: the issue does not say so yet, and that comes first.
    assert "not on the issue yet" in outcome.text and workflow.notify.sent == []
    assert github.writes() == [] and workflow.runner.launched == []
    run = the_run(workflow)
    assert run.state == QUEUED and run.issue_number == ISSUE and run.issue_type == "feature"
    assert run.requester_principal == requester.principal and run.requester_github_user_id is None
    assert run.reply_context == requester.reply_context
    assert run.main_sha == github.branches["main"] and run.planned_task_ids == ["T001", "T002", "T003"]


def test_the_start_is_recorded_on_the_issue_before_the_command_is_started(workflow, requester, github, tick, notices):
    run = start(workflow, tick, requester)
    assert run.state == IMPLEMENTING
    assert github.changes() == [("POST", f"/repos/{SLUG}/git/refs"), ("POST", f"/repos/{SLUG}/issues/{ISSUE}/comments")]
    assert github.branches[BRANCH] == run.main_sha
    [comment] = github.issue_comments(ISSUE)
    assert f"`{SPEC_DIR}`" in comment["body"] and f"`{BRANCH}`" in comment["body"]
    assert journals.marker(run.run_id, journals.START) in comment["body"]
    assert run.branch == {"name": BRANCH, "starting_sha": run.main_sha, "recorded_head": run.main_sha,
                          "owner_run_id": run.run_id}

    # They are told of the start as it is on the issue. A job was handed to a runner, which is not yet the
    # command being started, and nobody is told that it was.
    assert len(workflow.runner.launched) == 1 and run.invocations == [] and notices.codes() == ["started"]
    context, _, detail = notices.sent[0]
    assert context == requester.reply_context and detail["branch"] == BRANCH and detail["issue"] == ISSUE
    assert run.milestones[journals.START] == comment["id"]
    job = workflow.runner.job()
    assert (job["command"], job["mode"], job["branch"], job["checkout_sha"]) == (
        "/speckit-implement", "implementation", BRANCH, run.main_sha)

    assert workflow.runner.invoke() == {"recorded": True}
    assert notices.codes() == ["started"]  # that the command runs is kept, and is not another message
    [evidence] = the_run(workflow).invocations
    assert evidence["command"] == "/speckit-implement" and evidence["skill_path"] == SKILL_PATH


def test_ticks_and_requests_that_come_twice_start_one_run(workflow, requester, other_requester, github, tick):
    assert workflow.handle(ISSUE_REQUEST, requester).code == "queued"
    again = workflow.handle(SHORT_REQUEST, other_requester)
    assert again.code == "in_progress" and again.detail["state"] == QUEUED
    tick()
    tick()
    assert workflow.handle(ISSUE_REQUEST, requester).code == "in_progress"
    tick()
    assert len(workflow.runner.launched) == 1 and len(github.issue_comments(ISSUE)) == 1
    assert [path for _, path in github.changes()].count(f"/repos/{SLUG}/git/refs") == 1
    assert the_run(workflow).requester_principal == requester.principal  # the second asker did not take it over
    assert the_run(workflow).reply_context == requester.reply_context  # and what is told still goes to the first


def test_a_github_id_that_comes_with_a_request_is_not_kept(workflow, requester, github):
    import dataclasses
    claims = dataclasses.replace(requester, github_user_id=REQUESTER["id"])
    assert workflow.handle(ISSUE_REQUEST, claims).code == "queued"
    assert the_run(workflow).requester_github_user_id is None


def test_a_confirmation_from_another_conversation_leaves_the_answer_where_the_work_was_asked_for(
        workflow, requester, github, tick, notices):
    import dataclasses
    unverify(github)
    assert workflow.handle(ISSUE_REQUEST, requester).code == "awaiting_consent"
    elsewhere = dataclasses.replace(requester, reply_context=dict(requester.reply_context, channel="C2", thread="9.9"))
    assert workflow.handle(OVERRIDE, elsewhere).code == "queued"
    assert the_run(workflow).reply_context == requester.reply_context
    tick()
    [(context, code, _)] = notices.sent
    assert code == "started" and context == requester.reply_context


# --- the Plan gate ------------------------------------------------------------


def test_an_unverified_plan_waits_and_says_why_before_asking(workflow, requester, github, tick):
    unverify(github)
    outcome = workflow.handle(ISSUE_REQUEST, requester)
    assert outcome.code == "awaiting_consent" and outcome.detail["needed"] == ["override"]
    assert outcome.detail["plan"] == [{"check": "merged_plan_pull", "result": "fail", "reason": "no_linked_pull"}]
    said = outcome.text
    assert "appears unfinished" in said and "does not link" in said
    assert said.index("does not link") < said.index(OVERRIDE)  # the reason comes before the question
    tick()
    assert github.writes() == [] and workflow.runner.launched == []
    assert the_run(workflow).state == AWAITING_CONSENT and the_run(workflow).due_at is None


@pytest.mark.parametrize("text", [
    "ok", "yes", "sounds good, go ahead", "proceed", "Proceed despite the unverified Plan",
    f"Proceed with {SLUG}:specs/another despite the unverified Plan",
    f"Proceed with {ORG}/another:{SPEC_DIR} despite the unverified Plan",
    RESUME,  # consent to the other gate
    f"I will not say: {OVERRIDE}",
    f"> {OVERRIDE}",
])
def test_nothing_but_the_exact_instruction_for_this_target_is_consent(workflow, requester, github, tick, text):
    unverify(github)
    workflow.handle(ISSUE_REQUEST, requester)
    outcome = workflow.handle(text, requester)
    assert outcome is None or outcome.code in ("not_outstanding", "unresolved")
    tick()
    assert the_run(workflow).state == AWAITING_CONSENT and the_run(workflow).override_decision is None
    assert github.writes() == [] and workflow.runner.launched == []


def test_only_the_requester_can_give_the_consent(workflow, requester, other_requester, github, tick):
    unverify(github)
    workflow.handle(ISSUE_REQUEST, requester)
    assert workflow.handle(OVERRIDE, other_requester).code == "not_requester"
    tick()
    assert the_run(workflow).state == AWAITING_CONSENT and github.writes() == []


def test_an_explicit_override_starts_and_the_plan_stays_unverified(workflow, requester, github, tick):
    unverify(github)
    workflow.handle(ISSUE_REQUEST, requester)
    outcome = workflow.handle(f"Proceed with `{SLUG}:{SPEC_DIR}` despite the unverified Plan.", requester)
    assert outcome.code == "queued" and outcome.detail["plan_verified"] is False
    assert "unverified" in outcome.text
    tick()
    run = the_run(workflow)
    assert run.state == IMPLEMENTING and len(workflow.runner.launched) == 1
    assert run.plan_evidence["merge_result"] == "fail"  # an override is not a verification
    assert run.override_decision["consumed_at"] is not None
    assert "unverified" in github.issue_comments(ISSUE)[0]["body"]


def test_consent_given_for_facts_that_then_changed_is_asked_for_again(workflow, requester, github, tick):
    unverify(github)
    first = workflow.handle(ISSUE_REQUEST, requester)
    github.push("main", {f"{SPEC_DIR}/tasks.md": None}, message="tasks removed")
    outcome = workflow.handle(OVERRIDE, requester)
    assert outcome.code == "awaiting_consent" and outcome.detail["changed"] is True
    assert [check["check"] for check in outcome.detail["plan"]] == ["merged_plan_pull", "tasks_on_main"]
    assert outcome.detail["plan"] != first.detail["plan"]
    tick()
    assert github.writes() == [] and the_run(workflow).state == AWAITING_CONSENT
    assert workflow.handle(OVERRIDE, requester).code == "queued"  # for what was shown the second time


def test_a_plan_that_became_verified_needs_no_override(workflow, requester, github):
    unverify(github)
    workflow.handle(ISSUE_REQUEST, requester)
    github.link(ISSUE, PLAN_PULL)
    outcome = workflow.handle(ISSUE_REQUEST, requester)
    assert outcome.code == "queued" and outcome.detail["plan_verified"] is True


def test_a_consent_is_used_once(workflow, requester, github, tick):
    unverify(github)
    workflow.handle(ISSUE_REQUEST, requester)
    workflow.handle(OVERRIDE, requester)
    assert workflow.handle(OVERRIDE, requester).code == "not_outstanding"
    github.files("main").pop(SKILL_PATH)  # the start will stop for want of the command
    tick()
    assert the_run(workflow).state == BLOCKED
    # A new request is a new question: the old yes does not answer it.
    assert workflow.handle(ISSUE_REQUEST, requester).code == "awaiting_consent"
    assert the_run(workflow).override_decision is None


# --- existing work and resume -------------------------------------------------


def interrupted(workflow, tick, requester):
    """A run that made its branch, said so on the issue, and was then stopped by its runner."""
    start(workflow, tick, requester)
    workflow.runner.invoke()
    workflow.runner.will(blocked("validate", "tests_failed"))
    assert taken(workflow.runner.step())
    run = the_run(workflow)
    assert run.state == BLOCKED
    return run


def test_a_repeat_request_reports_what_exists_and_waits_for_permission(workflow, requester, github, tick):
    stopped = interrupted(workflow, tick, requester)
    before = github.writes()
    outcome = workflow.handle(WORK_REQUEST, requester)
    assert outcome.code == "awaiting_consent" and outcome.detail["needed"] == ["resume"]
    assert outcome.detail["existing"] == {"branch": BRANCH, "pulls": []}
    assert f"`{BRANCH}`" in outcome.text and RESUME in outcome.text
    tick()
    assert github.writes() == before and len(workflow.runner.launched) == 1
    assert the_run(workflow).run_id == stopped.run_id  # the same run, still stopped


def test_permission_to_resume_is_not_an_override_and_an_override_is_not_permission(workflow, requester, github, tick):
    interrupted(workflow, tick, requester)
    unverify(github)
    outcome = workflow.handle(ISSUE_REQUEST, requester)
    assert outcome.detail["needed"] == ["override", "resume"]  # every outstanding condition, at once
    assert OVERRIDE in outcome.text and RESUME in outcome.text
    half = workflow.handle(RESUME, requester)
    assert half.code == "awaiting_consent" and half.detail["needed"] == ["override"]
    tick()
    assert len(workflow.runner.launched) == 1
    assert workflow.handle(OVERRIDE, requester).code == "queued"


def test_an_authorized_resume_goes_on_without_doing_anything_twice(workflow, requester, github, tick, notices):
    stopped = interrupted(workflow, tick, requester)
    workflow.handle(ISSUE_REQUEST, requester)
    outcome = workflow.handle(RESUME, requester)
    assert outcome.code == "queued" and outcome.detail["resumed"] is True
    before = github.changes()
    tick()
    run = the_run(workflow)
    assert run.state == IMPLEMENTING and run.run_id == stopped.run_id
    assert github.changes() == before                    # no second branch, no second start comment
    assert len(github.issue_comments(ISSUE)) == 1
    assert len(workflow.runner.launched) == 2            # a new job, on the branch as it stands
    job = workflow.runner.job()
    assert job["checkout_sha"] == github.branches[BRANCH] and job["branch"] == BRANCH
    assert job["job_id"] != stopped.job["job_id"]


def test_progress_that_does_not_match_stops_with_an_explanation(workflow, requester, github, tick):
    interrupted(workflow, tick, requester)
    workflow.handle(ISSUE_REQUEST, requester)
    github.push(BRANCH, {"src/elsewhere.py": "x = 1\n"}, author="someone-else")
    before = github.writes()
    outcome = workflow.handle(RESUME, requester)
    assert outcome.code == "blocked" and outcome.detail["step"] == "branch"
    assert outcome.detail["reason"] == "diverged" and f"`{BRANCH}`" in outcome.text
    tick()
    assert github.writes() == before and len(workflow.runner.launched) == 1
    assert github.commits[github.branches[BRANCH]]["author"] == "someone-else"  # their work is as they left it


def test_a_branch_the_workflow_did_not_make_is_never_written_to(workflow, requester, github, tick):
    theirs = github.push(BRANCH, {"src/theirs.py": "x = 1\n"}, author="someone-else")
    outcome = workflow.handle(ISSUE_REQUEST, requester)
    assert outcome.code == "blocked" and outcome.detail == {
        "step": "branch", "reason": "not_owned", "branch": BRANCH, "pulls": [], "confirmed": []}
    assert workflow.handle(RESUME, requester).code == "not_outstanding"  # permission cannot make it ours
    tick()
    assert github.writes() == [] and github.branches[BRANCH] == theirs and workflow.runner.launched == []


def test_an_open_pull_request_from_the_branch_is_reported_with_its_link(workflow, requester, github):
    github.push(BRANCH, {"src/theirs.py": "x = 1\n"}, author="someone-else")
    github.add_pull(31, head=BRANCH, user="someone-else")
    outcome = workflow.handle(ISSUE_REQUEST, requester)
    assert outcome.detail["pulls"] == [f"https://github.com/{SLUG}/pull/31"]
    assert f"https://github.com/{SLUG}/pull/31" in outcome.text


# --- blockers -----------------------------------------------------------------


@pytest.mark.parametrize("failing, step, confirmed", [
    (f"POST /repos/{SLUG}/git/refs", "branch", []),
    (f"POST /repos/{SLUG}/issues/{ISSUE}/comments", "start_comment", ["branch"]),
])
def test_a_refused_step_stops_the_start_and_is_reported_with_what_was_confirmed(
        workflow, requester, github, tick, notices, failing, step, confirmed):
    github.fail(on=failing, status=403)
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    run = the_run(workflow)
    assert run.state == BLOCKED and run.blocker["step"] == step and run.blocker["reason"] == "refused"
    assert workflow.runner.launched == []  # the command is never started after a step that failed
    [(context, code, detail)] = notices.sent
    assert code == "blocked" and context == requester.reply_context
    assert detail["step"] == step and detail["confirmed"] == confirmed
    # They are told how to ask again, and that is by the issue.
    from common.spec_implementation import wording
    said = wording.notice(code, detail)
    assert f"`Please work on {SLUG}#{ISSUE}`" in said and ":specs/" not in said.split("ask again")[1]
    tick()
    assert len(notices.sent) == 1 and workflow.runner.launched == []


def test_a_start_comment_that_cannot_be_confirmed_blocks_and_is_not_posted_twice(workflow, requester, github, tick, notices):
    github.fail(on=f"POST /repos/{SLUG}/issues/{ISSUE}/comments", timeout=True, applied=True)
    github.fail(on=f"GET /repos/{SLUG}/issues/{ISSUE}/comments", status=503)
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    run = the_run(workflow)
    assert run.state == BLOCKED and run.blocker["step"] == "start_comment" and workflow.runner.launched == []
    assert run.blocker["reason"] == "unreadable"

    # Resumed, the comment that did arrive is found and the work goes on. One comment in all.
    workflow.handle(ISSUE_REQUEST, requester)
    assert workflow.handle(RESUME, requester).code == "queued"
    tick()
    assert the_run(workflow).state == IMPLEMENTING and len(github.issue_comments(ISSUE)) == 1
    assert len(workflow.runner.launched) == 1


def test_a_runner_that_cannot_be_started_is_a_blocker_not_a_start(workflow, requester, github, tick, notices):
    workflow.runner.refuse_launch = True
    workflow.handle(ISSUE_REQUEST, requester)
    tick()
    run = the_run(workflow)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("launch", "attempt_unavailable")
    assert notices.codes() == ["started", "blocked"]
    assert notices.sent[1][2]["confirmed"] == ["branch", "start_comment"]


def test_the_start_comment_is_the_app_s_and_nothing_else_is_posted(workflow, requester, github, tick):
    start(workflow, tick, requester)
    assert [comment["user"]["login"] for comment in github.comments.values()] == [BOT]
    assert github.open_pulls() == []


# --- where the app has no access (spec 007) -----------------------------------


def refused(github, workflow, requester):
    outcome = workflow.handle(WORK_REQUEST, requester)
    assert outcome.code == "issue_not_opened" and workflow.store.table.items == {} and github.writes() == []
    return outcome.text, outcome.detail


@pytest.mark.parametrize("arrange, reads", [
    (lambda hub: setattr(hub, "gone", True), []),
    (lambda hub: hub.fail(on="/access_tokens", status=422), []),
    (lambda hub: hub.fail(on=f"/issues/{ISSUE}", status=403), [f"/issues/{ISSUE}"]),
    (lambda hub: hub.fail(on=f"/issues/{ISSUE}", status=404), [f"/issues/{ISSUE}"]),
    (lambda hub: hub.issues.pop(ISSUE), [f"/issues/{ISSUE}"]),
], ids=["no installation", "rights not granted", "forbidden", "concealed", "no such issue"])
def test_an_issue_that_may_not_be_seen_and_one_that_does_not_exist_are_answered_alike(
        workflow, requester, github, tick, arrange, reads):
    arrange(github)
    assert refused(github, workflow, requester) == (
        f"I could not open issue #{ISSUE} in `{SLUG}`, so I have started nothing.",
        {"issue": ISSUE, "temporary": False})
    assert github.reads() == reads  # and nothing was looked at after it
    tick()
    assert workflow.runner.launched == []


REQUIRED_READS = [f"/repos/{SLUG}/issues?", f"/repos/{SLUG}/issues/comments", "/contents/specs?",
                  f"/contents/{SPEC_DIR}/", f"/contents/{SPEC_DIR}/tasks.md",
                  f"GET /repos/{SLUG}/pulls/{PLAN_PULL}", f"GET /repos/{SLUG}/pulls?",
                  f"/issues/{ISSUE}/timeline", "/git/ref/heads/"]


@pytest.mark.parametrize("denied", REQUIRED_READS)
def test_a_read_the_app_is_denied_later_is_nothing_that_can_be_waved_through(workflow, requester, github, tick, denied):
    github.fail(on=denied, status=403, times=50)
    outcome = workflow.handle(ISSUE_REQUEST, requester)
    assert outcome.code == "unresolved" and outcome.detail == {"reason": "denied"}
    assert "Proceed with" not in outcome.text and "try again" not in outcome.text.lower()
    assert "access" in outcome.text and "changed nothing" in outcome.text
    assert workflow.handle(OVERRIDE, requester).code in ("not_outstanding", "unresolved")
    tick()
    assert the_run(workflow) is None and github.writes() == [] and workflow.runner.launched == []


@pytest.mark.parametrize("at", ["tasks.md", f"/pulls/{PLAN_PULL}"])
def test_what_is_not_to_be_seen_because_access_was_just_lost_is_not_taken_for_an_unfinished_plan(
        workflow, requester, github, monkeypatch, at):
    send = github.send

    def losing(method, url, headers, body, timeout):
        github.gone = github.gone or at in url
        return send(method, url, headers, body, timeout)
    monkeypatch.setattr(workflow.app, "send", losing)
    outcome = workflow.handle(ISSUE_REQUEST, requester)
    assert outcome.code == "unresolved" and outcome.detail == {"reason": "denied"} and the_run(workflow) is None


def test_a_confirmation_where_the_app_has_no_access_changes_nothing_and_offers_nothing(workflow, requester, github):
    unverify(github)
    assert workflow.handle(ISSUE_REQUEST, requester).code == "awaiting_consent"
    before = workflow.store.table.items.copy()
    github.gone = True
    outcome = workflow.handle(OVERRIDE, requester)
    assert outcome.code == "unresolved" and outcome.detail == {"reason": "denied"}
    assert "Proceed with" not in outcome.text and workflow.store.table.items == before and github.writes() == []
