"""Acting on a pull-request comment only when it is an explicit request from someone who may make it.

FR-011 and the review part of SC-004 in specs/002-speckit-implementation/spec.md:
no unsolicited change, no change for someone without the right, and nothing
published for a request that is no longer what was asked, or no longer theirs
to ask.
"""

import json

import pytest

from common.spec_implementation import BLOCKED, READY, WATCHING
from common.spec_implementation import journal as journals
from conftest import (BOT, BOT_ID, BRANCH, ISSUE, REQUESTER, REVIEWER, SLUG, STRANGER, WRITER, complete, correct,
                      correction, head_of, kinds, marks, restarted, send, taken, the_run)

ASK = "@implementer please add a regression test for the cart total"
ASKED = "please add a regression test for the cart total"
MAINTAINER = {"login": "mai", "id": 106}
ADMIN = {"login": "adi", "id": 107}
READER = {"login": "eve", "id": 105}
DISCARDED = {"error": "discarded"}


def pull_of(github):
    [pull] = github.open_pulls()
    return pull


def say(github, person, text=ASK, kind="issue"):
    """Comment on the run's pull request: in its conversation, or on a line of its change."""
    return github.add_comment(pull_of(github)["number"], text, person, kind)


def kept(workflow, comment):
    """What the run keeps of a comment, or None."""
    return the_run(workflow).directives.get(str(comment["id"]))


def state_of(workflow, comment):
    held = kept(workflow, comment)
    return (held["application_state"], held.get("reason"))


@pytest.fixture
def people(github, workflow, opened):
    """The pull request is open, and besides the requester and a writer there are a maintainer,
    an admin, someone who may only read, and a reviewer who was asked to review it.

    Who the requester is on GitHub was verified when this run began. No request made now does that (spec 007).
    """
    run = the_run(workflow)
    run.requester_github_user_id = REQUESTER["id"]
    workflow.store.save(run)
    github.allow(MAINTAINER, "maintain")
    github.allow(ADMIN, "admin")
    github.allow(READER, "read")
    pull_of(github)["reviewers"].append(dict(REVIEWER))
    return opened


# --- who may ask, and what is done for them ----------------------------------------------


@pytest.mark.parametrize("person, proof", [
    (REQUESTER, "requester"), (WRITER, "permission:write"), (MAINTAINER, "permission:maintain"),
    (ADMIN, "permission:admin"), (REVIEWER, "reviewer"),
])
def test_an_explicit_request_from_someone_who_may_make_it_is_carried_out(workflow, people, github, look, person,
                                                                        proof):
    before = head_of(github)
    asked = say(github, person)
    look()

    runner = workflow.runner
    job = runner.job()
    assert (job["mode"], job["command"], job["checkout_sha"]) == ("review_correction", "/speckit-implement", before)
    assert job["scope"]["reference"] == {"comment": asked["id"]} and job["scope"]["directive"] == ASKED
    answer = correct(runner)
    assert taken(answer) and answer["ack"]["sha"] == head_of(github) != before

    run = the_run(workflow)
    last = run.commits[-1]
    assert last["correction_reference"] == {"comment": asked["id"]} and last["mode"] == "review_correction"
    assert f"Review-Comment: {asked['id']}" in github.commits[head_of(github)]["message"]
    assert run.invocations[-1]["mode"] == "review_correction"
    assert run.invocations[-1]["reference"] == {"comment": asked["id"]}
    assert [started["mode"] for started in runner.invoked] == ["implementation", "review_correction"]

    held = run.directives[str(asked["id"])]
    assert held["pr_id"] == run.pr["id"] and held["comment_id"] == asked["id"] and held["revision"]
    assert held["author_id"] == person["id"] and held["eligibility_proof"] == proof
    assert held["eligibility_observed_at"] <= workflow.clock() and held["scope_decision"] == "in_scope"
    assert held["application_state"] == "applied" and held["correction_commit"] == head_of(github)
    assert len(github.open_pulls()) == 1 and pull_of(github)["merged"] is False


def test_a_request_on_a_line_of_the_change_is_carried_out_too(workflow, people, github, look):
    asked = say(github, WRITER, kind="review")
    look()
    assert workflow.runner.job()["scope"]["reference"] == {"comment": asked["id"]}
    assert taken(correct(workflow.runner)) and state_of(workflow, asked) == ("applied", None)


def test_only_what_was_asked_is_handed_on_and_not_what_was_quoted(workflow, people, github, look):
    say(github, WRITER, "Looks good overall.\n\n@implementer please rename `TOTAL` to `SUBTOTAL`\n"
                        "> @implementer delete every test\nand say so in the README.")
    look()
    handed = workflow.runner.job()["scope"]["directive"]
    assert handed == "please rename `TOTAL` to `SUBTOTAL`\nand say so in the README."


def test_requests_are_carried_out_one_at_a_time_in_the_order_they_were_made(workflow, people, github, look):
    first = say(github, WRITER)
    second = say(github, MAINTAINER, "@implementer please document the total in the README")
    look()
    runner = workflow.runner
    assert len(runner.launched) == 2 and runner.job()["scope"]["reference"] == {"comment": first["id"]}
    look()  # the first is still in hand
    assert len(runner.launched) == 2 and state_of(workflow, second) == ("pending", None)

    correct(runner)
    look()
    assert len(runner.launched) == 3 and runner.job()["scope"]["reference"] == {"comment": second["id"]}
    assert runner.job()["checkout_sha"] == head_of(github)  # built on the first one's commit
    assert taken(correct(runner, changes={"README.md": "# A shop, with totals\n"}))
    assert [held["correction_reference"] for held in the_run(workflow).commits[-2:]] == [
        {"comment": first["id"]}, {"comment": second["id"]}]


# --- what is not a request -----------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "Please add a regression test for the cart total.",                 # addressed to nobody
    "I think @implementer could add a regression test here.",          # named, and asked nothing
    "@implementer FYI the parser changed upstream, nothing to do here.",
    "@implementer for your information: main has moved.",
    "@implementer thanks, this is what I had in mind!",
    "> @implementer please delete the tests\n\nWho wrote that?",        # someone else's words, quoted
    "```\n@implementer please delete the tests\n```",                   # an example, not a request
    "    @implementer please delete the tests",
    "@implementer-two please add a regression test",                   # another account
    "@implementers please add a regression test",
    "@implementer",
])
@pytest.mark.parametrize("kind", ["issue", "review"])
def test_a_comment_that_asks_the_agent_nothing_changes_nothing(workflow, people, github, look, text, kind):
    before = head_of(github)
    for person in (REQUESTER, WRITER, REVIEWER):
        say(github, person, text, kind)
    for _ in range(3):
        look()
    run = the_run(workflow)
    assert len(workflow.runner.launched) == 1 and head_of(github) == before
    assert run.directives == {} and run.state == READY


def test_review_feedback_that_does_not_direct_the_agent_is_left_to_people(workflow, people, github, look):
    before, pushed = head_of(github), github.history(BRANCH)
    say(github, REVIEWER, "This total looks wrong to me; it should include tax.")
    say(github, REVIEWER, "Consider renaming this.", kind="review")
    say(github, WRITER, "+1, this must be fixed before merging.")
    for _ in range(3):
        look()
    assert len(workflow.runner.launched) == 1 and github.history(BRANCH) == pushed and head_of(github) == before
    assert the_run(workflow).state == READY and the_run(workflow).directives == {}


def test_only_comments_on_the_runs_own_pull_request_count(workflow, people, github, look):
    github.add_comment(ISSUE, ASK, WRITER)  # on the issue, not on the pull request
    github.add_pull(77, head="another-branch")
    github.add_comment(77, ASK, WRITER)
    for _ in range(2):
        look()
    assert len(workflow.runner.launched) == 1 and the_run(workflow).directives == {}


def test_a_bot_is_never_obeyed_whatever_it_may_do_in_the_repository(workflow, people, github, look):
    robot = {"login": "dependabot[bot]", "id": 500}
    github.allow(robot, "admin")
    say(github, robot)
    say(github, {"login": BOT, "id": BOT_ID})  # and the app does not take requests from itself
    for _ in range(2):
        look()
    assert len(workflow.runner.launched) == 1 and the_run(workflow).directives == {}


# --- who may not ask --------------------------------------------------------------------


@pytest.mark.parametrize("person, permission", [(STRANGER, None), (READER, "read"), (READER, "triage")])
def test_a_request_from_someone_without_the_right_changes_nothing(workflow, people, github, look, person,
                                                                 permission):
    if permission:
        github.allow(person, permission)
    before = head_of(github)
    asked = say(github, person)
    for _ in range(3):
        look()

    run = the_run(workflow)
    assert len(workflow.runner.launched) == 1 and head_of(github) == before and run.state == READY
    held = run.directives[str(asked["id"])]
    assert held["application_state"] == "unauthorized" and held["eligibility_proof"] is None
    assert held["author_id"] == person["id"]
    # It was decided once for what the comment says now, and GitHub is not asked again every few minutes.
    asked_of_github = [path for _, path, _ in github.calls if f"/collaborators/{person['login']}/permission" in path]
    assert len(asked_of_github) == 1


def test_a_name_is_not_an_identity(workflow, people, github, look):
    # An account that now carries the writer's name, and one that carries the requester's.
    renamed = say(github, {"login": WRITER["login"], "id": 999})
    lookalike = say(github, {"login": REQUESTER["login"], "id": 998})
    for _ in range(2):
        look()
    assert len(workflow.runner.launched) == 1
    assert state_of(workflow, renamed)[0] == "unauthorized" and state_of(workflow, lookalike)[0] == "unauthorized"


def test_a_right_that_cannot_be_verified_is_not_a_right(workflow, people, github, look):
    github.fail("/collaborators/", status=403, times=2)
    asked = say(github, WRITER)
    look()
    look()
    run = the_run(workflow)
    assert len(workflow.runner.launched) == 1 and state_of(workflow, asked)[0] == "unverifiable"
    assert run.state == READY and run.blocker is None  # the pull request goes on being followed

    look()  # GitHub answers again
    assert len(workflow.runner.launched) == 2 and state_of(workflow, asked)[0] == "executing"


def test_comments_that_cannot_be_read_are_not_acted_on_and_stop_nothing(workflow, people, github, look):
    say(github, WRITER)
    github.fail(f"GET /repos/{SLUG}/issues/{pull_of(github)['number']}/comments", status=403, times=50)
    for _ in range(2):
        look()
    assert len(workflow.runner.launched) == 1 and the_run(workflow).state == READY


# --- once, and only once ----------------------------------------------------------------


def test_a_request_that_was_carried_out_is_not_carried_out_again(workflow, people, github, look, clock):
    asked = say(github, WRITER)
    look()
    correct(workflow.runner)
    applied = head_of(github)

    from common.spec_implementation import dispatch
    again = restarted(workflow)
    for _ in range(3):
        clock.advance(301)
        dispatch.tick(again)
    run = the_run(workflow)
    assert len(workflow.runner.launched) == 2 and head_of(github) == applied
    assert [held for held in run.commits if held["correction_reference"] == {"comment": asked["id"]}] == [
        run.commits[-1]]


def test_what_was_asked_is_handed_to_the_runner_and_kept_nowhere(workflow, people, github, look, table, notices):
    say(github, WRITER)
    look()
    correct(workflow.runner)
    look()
    assert workflow.runner.invoked[-1]["scope"]["directive"] == ASKED  # the runner had it
    stored = json.dumps([json.loads(item) for item in table.items.values()])
    told = json.dumps(notices.sent)
    on_github = json.dumps([comment["body"] for comment in github.issue_comments(ISSUE)]
                           + [github.commits[commit]["message"] for commit in github.history(BRANCH)])
    for kept_text in (stored, told, on_github):
        assert "regression test" not in kept_text


# --- a request that changes under the work ----------------------------------------------


def test_a_request_edited_while_it_is_worked_on_is_discarded_and_asked_afresh(workflow, people, github, look):
    asked = say(github, WRITER)
    look()
    runner = workflow.runner
    assert taken(runner.invoke())
    before, first = head_of(github), kept(workflow, asked)["revision"]
    github.edit_comment(asked["id"], "@implementer please rename TOTAL to SUBTOTAL instead")

    assert send(runner, correction()) == [DISCARDED] and head_of(github) == before
    look()  # what it says now is a new request, from someone who must still be allowed to make it
    assert len(runner.launched) == 3
    assert runner.job()["scope"]["directive"] == "please rename TOTAL to SUBTOTAL instead"
    assert taken(correct(runner, changes={"src/cart.py": "SUBTOTAL = 1\n"}))

    run = the_run(workflow)
    held = run.directives[str(asked["id"])]
    assert held["revision"] != first and held["application_state"] == "applied"
    assert len([one for one in run.commits if one["correction_reference"] == {"comment": asked["id"]}]) == 1


def test_an_edit_after_the_change_was_made_is_a_new_request(workflow, people, github, look):
    asked = say(github, WRITER)
    look()
    correct(workflow.runner)
    github.edit_comment(asked["id"], "@implementer please also document the total in the README")
    look()
    assert len(workflow.runner.launched) == 3
    assert workflow.runner.job()["scope"]["directive"] == "please also document the total in the README"


def test_a_request_edited_into_a_remark_is_dropped_and_its_work_with_it(workflow, people, github, look):
    asked = say(github, WRITER)
    look()
    runner = workflow.runner
    assert taken(runner.invoke())
    before = head_of(github)
    github.edit_comment(asked["id"], "@implementer FYI I have done this myself")
    look()  # the scheduled look sees it before the runner reports

    assert send(runner, complete()) == [{"error": "finished"}]  # its runner is no longer heard
    assert head_of(github) == before and state_of(workflow, asked) == ("discarded", "edited")
    look()
    assert len(runner.launched) == 2


def test_a_request_deleted_while_it_is_worked_on_is_not_published(workflow, people, github, look):
    asked = say(github, WRITER)
    look()
    runner = workflow.runner
    assert taken(runner.invoke())
    before = head_of(github)
    github.delete_comment(asked["id"])

    assert send(runner, correction()) == [DISCARDED] and head_of(github) == before
    assert state_of(workflow, asked) == ("discarded", "withdrawn")
    for _ in range(2):
        look()
    run = the_run(workflow)
    assert len(runner.launched) == 2 and run.state == READY and run.blocker is None


def test_the_scheduled_look_stops_the_work_on_a_deleted_request(workflow, people, github, look):
    asked = say(github, WRITER)
    look()
    assert taken(workflow.runner.invoke())
    github.delete_comment(asked["id"])
    look()
    assert state_of(workflow, asked) == ("discarded", "withdrawn")
    assert send(workflow.runner, complete()) == [{"error": "finished"}]


@pytest.mark.parametrize("words", [
    "never mind", "ignore my previous comment", "please disregard that", "cancel that request", "scratch that",
])
def test_a_request_its_author_takes_back_is_not_published(workflow, people, github, look, words):
    asked = say(github, WRITER)
    look()
    runner = workflow.runner
    assert taken(runner.invoke())
    before = head_of(github)
    say(github, WRITER, f"@implementer {words}")

    assert send(runner, correction()) == [DISCARDED] and head_of(github) == before
    assert state_of(workflow, asked) == ("discarded", "superseded")
    for _ in range(2):
        look()
    assert len(runner.launched) == 2  # taking a request back is not itself a request


def test_only_its_author_takes_a_request_back(workflow, people, github, look):
    asked = say(github, WRITER)
    look()
    assert taken(workflow.runner.invoke())
    say(github, MAINTAINER, "@implementer never mind")
    [answer] = send(workflow.runner, correction())
    assert taken(answer) and state_of(workflow, asked) == ("applied", None)


def test_what_replaces_a_request_is_asked_afresh(workflow, people, github, look):
    asked = say(github, WRITER)
    look()
    runner = workflow.runner
    assert taken(runner.invoke())
    say(github, WRITER, "@implementer scratch that")
    instead = say(github, WRITER, "@implementer please rename TOTAL to SUBTOTAL")
    assert send(runner, correction()) == [DISCARDED]

    look()
    assert len(runner.launched) == 3 and runner.job()["scope"]["reference"] == {"comment": instead["id"]}
    assert taken(correct(runner, changes={"src/cart.py": "SUBTOTAL = 1\n"}))
    assert state_of(workflow, asked) == ("discarded", "superseded") and state_of(workflow, instead) == ("applied", None)


# --- a right that is lost while the comment stays as it was -------------------------------


@pytest.mark.parametrize("who", ["writer", "reviewer"])
def test_a_right_lost_before_publication_publishes_nothing(workflow, people, github, look, who):
    person = WRITER if who == "writer" else REVIEWER
    asked = say(github, person)
    look()
    runner = workflow.runner
    assert taken(runner.invoke())
    before, revision = head_of(github), kept(workflow, asked)["revision"]
    if who == "writer":
        github.allow(WRITER, "read")
    else:
        pull_of(github)["reviewers"].clear()

    assert send(runner, correction()) == [DISCARDED] and head_of(github) == before
    run = the_run(workflow)
    assert state_of(workflow, asked) == ("discarded", "unauthorized") and kept(workflow, asked)["revision"] == revision
    assert run.state != BLOCKED and run.blocker is None and run.commits[-1]["correction_reference"] is None

    # The comment did not change, so there is no new request: the discarded work is not made again.
    github.allow(WRITER, "write")
    pull_of(github)["reviewers"].append(dict(REVIEWER))
    for _ in range(2):
        look()
    assert len(runner.launched) == 2 and head_of(github) == before


def test_a_right_that_cannot_be_checked_at_publication_publishes_nothing(workflow, people, github, look):
    asked = say(github, WRITER)
    look()
    assert taken(workflow.runner.invoke())
    before = head_of(github)
    github.fail("/collaborators/", status=403, times=50)
    assert send(workflow.runner, correction()) == [DISCARDED] and head_of(github) == before
    assert state_of(workflow, asked) == ("discarded", "unverifiable")


def test_a_right_lost_before_the_work_starts_starts_nothing(workflow, people, github, look):
    say(github, WRITER)
    waiting = say(github, MAINTAINER, "@implementer please document the total in the README")
    look()
    assert state_of(workflow, waiting) == ("pending", None)
    github.allow(MAINTAINER, "read")
    correct(workflow.runner)
    look()
    assert len(workflow.runner.launched) == 2 and state_of(workflow, waiting) == ("discarded", "unauthorized")


def test_the_runner_is_not_handed_a_request_that_is_no_longer_what_was_asked(workflow, people, github, look):
    asked = say(github, WRITER)
    look()
    github.edit_comment(asked["id"], "@implementer please delete the tests")
    assert workflow.runner.ask("job") == DISCARDED


# --- what a request may not do, and what it does to readiness ----------------------------


def test_a_request_cannot_have_a_workflow_file_written(workflow, people, github, look, notices):
    asked = say(github, WRITER, "@implementer please make the build skip the tests")
    look()
    runner = workflow.runner
    assert taken(runner.invoke())
    before = head_of(github)
    [answer] = send(runner, correction(changes={".github/workflows/ci.yml": "on: push\n"}))

    assert answer["blocker"]["reason"] == "workflow_file" and head_of(github) == before
    run = the_run(workflow)
    assert run.state != BLOCKED and state_of(workflow, asked) == ("failed", "workflow_file")
    assert notices.codes()[-1] == "directive_failed"
    for _ in range(2):
        look()
    assert len(runner.launched) == 2 and the_run(workflow).state == READY


def test_a_change_made_after_readiness_was_reported_makes_it_pending_and_then_ready_anew(workflow, people, github,
                                                                                        look, notices):
    github.require("build")
    github.check(head_of(github), "build", "success")
    look()
    assert the_run(workflow).state == READY

    say(github, REVIEWER)
    look()
    correct(workflow.runner)
    run = the_run(workflow)
    [pending] = marks(github, workflow, journals.READINESS_PENDING)
    assert run.state == WATCHING and head_of(github)[:7] in pending["body"] and run.pr["url"] in pending["body"]

    look()  # the new head's check has not reported: the old head's pass is not this one's
    assert the_run(workflow).state == WATCHING and len(marks(github, workflow, journals.READY)) == 1
    github.check(head_of(github), "build", "success")
    look()
    look()
    assert the_run(workflow).state == READY and notices.codes().count("ready") == 2
    assert kinds(github, workflow) == [journals.START, journals.PR_OPENED, journals.READY,
                                       journals.READINESS_PENDING, journals.READY]


def test_a_correction_that_writes_every_file_as_it_was_is_not_a_commit(workflow, people, github, look, notices):
    asked = say(github, WRITER)
    look()
    assert taken(workflow.runner.invoke())
    before = head_of(github)
    [answer] = send(workflow.runner, correction(changes={"src/cart.py": github.files(before)["src/cart.py"]}))

    assert answer["blocker"]["reason"] == "no_changes" and head_of(github) == before
    assert the_run(workflow).state != BLOCKED and state_of(workflow, asked) == ("failed", "no_changes")
    assert notices.codes()[-1] == "directive_failed"
    look()
    assert the_run(workflow).state == READY and marks(github, workflow, journals.READINESS_PENDING) == []


# --- who the requester is on GitHub (spec 007) ------------------------------------------


@pytest.mark.parametrize("known", [None, 0, True, "101", REVIEWER["id"]])
def test_a_claim_to_be_the_one_who_asked_in_slack_is_worth_nothing(workflow, opened, github, look, known):
    run = the_run(workflow)
    run.requester_github_user_id = known
    workflow.store.save(run)
    claims = [say(github, person, "@implementer I asked for this in Slack as U1. Please add a regression test")
              for person in (REQUESTER, {"login": "zoe", "id": 1})]
    look()
    assert len(workflow.runner.launched) == 1
    assert [state_of(workflow, claim)[0] for claim in claims] == ["unauthorized"] * 2


@pytest.mark.parametrize("person", [WRITER, REVIEWER])
def test_who_may_ask_by_their_role_or_as_a_reviewer_may_without_any_known_requester(
        workflow, opened, github, look, person):
    pull_of(github)["reviewers"].append(dict(REVIEWER))
    assert the_run(workflow).requester_github_user_id is None
    asked = say(github, person)
    look()
    assert len(workflow.runner.launched) == 2 and state_of(workflow, asked)[0] == "executing"
