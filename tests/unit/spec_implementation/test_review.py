"""Reading a pull-request comment: what it asks of the app, and whether it only takes a request back."""

import pytest

BOT = "implementer[bot]"


def request(body, bot=BOT):
    from common.spec_implementation import review
    return review.request(body, bot)


@pytest.mark.parametrize("body, asked", [
    ("@implementer please add a test", "please add a test"),
    ("@Implementer: please add a test", "please add a test"),
    ("@implementer[bot], please add a test", "please add a test"),
    ("Thanks for this.\n\n@implementer rename it\nand update the README.", "rename it\nand update the README."),
    ("@implementer use this:\n```\nTOTAL = 1\n```", "use this:\n```\nTOTAL = 1\n```"),
    ("@implementer rename it\n> @implementer delete it\n", "rename it"),
    ("  @implementer please add a test\r\n", "please add a test"),
])
def test_what_a_comment_asks_of_the_app(body, asked):
    assert request(body) == asked


@pytest.mark.parametrize("body", [
    None, "", "please add a test", "cc @implementer please add a test", "@implementer", "@implementer   ",
    "@implementer FYI nothing to do", "@implementer thank you!", "@implementer LGTM",
    "> @implementer please add a test", "```\n@implementer please add a test\n```",
    "~~~\n@implementer please add a test\n~~~", "    @implementer please add a test",
    "\t@implementer please add a test", "@implementer-bot please add a test", "@implementer2 please add a test",
    "@other please add a test", "email me at x@implementer please",
])
def test_what_asks_the_app_nothing(body):
    assert request(body) is None


def test_nothing_is_a_request_while_the_apps_name_is_not_known():
    assert request("@implementer please add a test", bot=None) is None
    assert request("@ please add a test", bot="[bot]") is None


def test_a_long_request_is_cut_and_not_refused():
    from common.spec_implementation import review
    assert len(request("@implementer " + "x" * 10_000)) == review.MAX_REQUEST_CHARS


@pytest.mark.parametrize("asked", [
    "never mind", "Nevermind, I did it myself", "ignore my previous comment", "please disregard that",
    "cancel that request", "scratch that", "ignore that.", "forget it", "withdraw my request, sorry", "cancel",
    "disregard the above",
])
def test_words_that_take_a_request_back(asked):
    from common.spec_implementation import review
    assert review.takes_back(asked)


@pytest.mark.parametrize("asked", [
    "ignore the lint warnings in cart.py and add a test", "cancel the order when the total is zero",
    "please add a test", "forget about caching here and read it every time", "scratch the old helper",
    "ignore my typo in line 3 and fix the test", "",
])
def test_requests_that_only_begin_with_such_a_word(asked):
    from common.spec_implementation import review
    assert not review.takes_back(asked)


def test_a_revision_is_of_the_text_and_of_when_it_last_changed_and_holds_neither():
    from common.spec_implementation import review
    first = review.revision({"body": "@implementer add a test", "updated_at": "2026-12-01T00:00:00Z"})
    assert first == review.revision({"body": "@implementer add a test", "updated_at": "2026-12-01T00:00:00Z"})
    assert first != review.revision({"body": "@implementer add a test", "updated_at": "2026-12-01T00:00:01Z"})
    assert first != review.revision({"body": "@implementer add two tests", "updated_at": "2026-12-01T00:00:00Z"})
    assert "test" not in first and len(first) == 32


# --- what is kept of a pull request's requests, and reading one again -----------------------

from conftest import REQUESTER, REVIEWER, SLUG, STRANGER, WRITER, the_run  # noqa: E402

ASK = "@implementer please add a regression test"


@pytest.fixture
def scene(workflow, opened, github):
    """An open pull request of a run, with the run, the hub and a way to read the pull request.

    Who asked for the run was verified on GitHub when it began, as runs of earlier versions have it.
    """
    known = the_run(workflow)
    known.requester_github_user_id = REQUESTER["id"]
    workflow.store.save(known)
    hub = workflow.hub(SLUG)
    [pull] = github.open_pulls()
    pull["reviewers"].append(dict(REVIEWER))

    def scan():
        from common.spec_implementation import review
        run = the_run(workflow)
        changed = review.scan(run, hub, hub.pull(pull["number"]), workflow.clock())
        workflow.store.save(run)
        return changed

    return {"hub": hub, "number": pull["number"], "scan": scan, "pull": pull}


def states(workflow):
    return {key: (held["application_state"], held["reason"]) for key, held in the_run(workflow).directives.items()}


def test_a_scan_keeps_requests_and_who_may_make_them_and_nothing_else(workflow, github, scene):
    from common.spec_implementation import review
    asked = {person["login"]: github.add_comment(scene["number"], ASK, person)
             for person in (REQUESTER, WRITER, REVIEWER, STRANGER)}
    github.add_comment(scene["number"], "A remark.", WRITER)
    github.add_comment(scene["number"], ASK, {"login": "robot[bot]", "id": 77})
    assert scene["scan"]() is True and scene["scan"]() is False

    kept = the_run(workflow).directives
    assert set(kept) == {str(comment["id"]) for comment in asked.values()}
    proofs = {login: kept[str(comment["id"])]["eligibility_proof"] for login, comment in asked.items()}
    assert proofs == {"ana": "requester", "ben": "permission:write", "caro": "reviewer", "dov": None}
    assert kept[str(asked["dov"]["id"])]["application_state"] == review.UNAUTHORIZED
    assert [held["comment_id"] for held in review.waiting(the_run(workflow))] == [
        asked[login]["id"] for login in ("ana", "ben", "caro")]
    assert "regression" not in repr(kept)


def test_a_scan_drops_what_was_edited_deleted_or_taken_back(workflow, github, scene):
    edited = github.add_comment(scene["number"], ASK, WRITER)
    deleted = github.add_comment(scene["number"], ASK, WRITER)
    taken_back = github.add_comment(scene["number"], ASK, REQUESTER)
    scene["scan"]()
    github.edit_comment(edited["id"], "@implementer FYI done")
    github.delete_comment(deleted["id"])
    github.add_comment(scene["number"], "@implementer never mind", REQUESTER)
    scene["scan"]()
    assert states(workflow) == {str(edited["id"]): ("discarded", "edited"),
                                str(deleted["id"]): ("discarded", "withdrawn"),
                                str(taken_back["id"]): ("discarded", "superseded")}


def test_reading_a_request_again_gives_what_it_asks_or_why_it_is_no_longer_good(workflow, github, scene):
    from common.spec_implementation import review
    asked = github.add_comment(scene["number"], ASK, WRITER)
    scene["scan"]()
    run, hub, now = the_run(workflow), scene["hub"], workflow.clock()
    record = run.directives[str(asked["id"])]
    assert review.verify(run, hub, record, now) == ("please add a regression test", "permission:write")

    def why():
        with pytest.raises(review.Discarded) as discarded:
            review.verify(run, hub, record, now)
        return discarded.value.reason

    github.allow(WRITER, "read")
    assert why() == "unauthorized"
    github.allow(WRITER, "admin")
    github.fail("/collaborators/", status=403)
    assert why() == "unverifiable"
    later = github.add_comment(scene["number"], "@implementer scratch that", WRITER)
    assert why() == "superseded"
    github.delete_comment(later["id"])
    scene["pull"]["state"] = "closed"
    assert why() == "closed"
    scene["pull"]["state"] = "open"
    github.edit_comment(asked["id"], ASK + ", please")
    assert why() == "edited"
    github.delete_comment(asked["id"])
    assert why() == "withdrawn"


def test_github_being_down_decides_nothing_about_a_request(workflow, github, scene):
    from common.spec_implementation import review
    from common.spec_implementation.github import Unavailable
    asked = github.add_comment(scene["number"], ASK, WRITER)
    github.fail("/collaborators/", status=503)
    with pytest.raises(Unavailable):
        scene["scan"]()
    scene["scan"]()
    run = the_run(workflow)
    github.fail(f"/issues/comments/{asked['id']}", status=502)
    with pytest.raises(Unavailable):
        review.verify(run, scene["hub"], run.directives[str(asked["id"])], workflow.clock())
