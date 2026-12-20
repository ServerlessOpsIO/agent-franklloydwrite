"""The workflow's own way to GitHub: what it may ask, and how an answer is read."""

import json
from pathlib import Path

import pytest

from common.github import app as publisher_app
from common.spec_implementation import github as transport
from conftest import BOT, ERROR_TEXT, ISSUE, ORG, PLAN_PULL, REPO, SLUG, SPEC_DIR, WRITER

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def hub(app):
    return transport.GitHub(app, REPO)


def test_the_app_asks_for_its_own_rights_and_the_publisher_s_are_as_they_were(hub, github):
    hub.about()
    [request] = github.token_requests
    assert request == {"repositories": [REPO], "permissions": transport.PERMISSIONS}
    assert publisher_app.PERMISSIONS == {"contents": "write", "pull_requests": "write", "metadata": "read"}
    assert publisher_app.App.permissions is publisher_app.PERMISSIONS


def test_the_workflow_is_the_agent_s_one_app_with_wider_rights_in_its_token(monkeypatch):
    # The same client ID and key as the publisher, and no settings of its own.
    assert (transport.ENV_CLIENT_ID, transport.ENV_KEY_SECRET) == (
        publisher_app.ENV_CLIENT_ID, publisher_app.ENV_KEY_SECRET)
    monkeypatch.setenv(publisher_app.ENV_CLIENT_ID, "Iv23liAGENT")
    monkeypatch.setenv(publisher_app.ENV_KEY_SECRET, "arn:agent-key")
    for app in (transport.ImplementationApp("ExampleOrg"), publisher_app.App("ExampleOrg")):
        assert (app.client_id, app.secret_id) == ("Iv23liAGENT", "arn:agent-key")
    assert not (ROOT / "apps/github/implementation-manifest.json").exists()


def test_the_manifest_asks_for_exactly_what_the_workflow_uses():
    manifest = json.loads((ROOT / "apps/github/manifest.json").read_text())
    assert manifest["default_permissions"] == transport.PERMISSIONS
    for never in ("workflows", "administration", "actions"):
        assert never not in manifest["default_permissions"]


def test_there_is_no_way_to_merge_close_delete_or_force(hub):
    names = [name for name in dir(hub) if not name.startswith("_")]
    for never in ("merge", "close", "delete", "force", "update_pull", "dismiss"):
        assert not any(never in name for name in names), never


def test_a_thing_that_is_not_there_is_none_and_a_failed_read_is_not(hub, github):
    assert hub.issue(999) is None
    assert hub.branch_head("no-such-branch") is None
    assert hub.file(f"{SPEC_DIR}/nothing.md", "main") is None
    github.fail(on="GET /repos/ExampleOrg/shop/issues/7", status=403)
    with pytest.raises(transport.Unavailable) as failed:
        hub.issue(ISSUE)
    assert failed.value.reason == "forbidden"
    github.fail(on="/issues/7", timeout=True)
    with pytest.raises(transport.Unavailable):
        hub.issue(ISSUE)


def test_a_rate_limit_says_how_long_to_wait(hub, github):
    github.fail(on="/issues/7", status=429, headers={"retry-after": "120"})
    with pytest.raises(transport.Unavailable) as failed:
        hub.issue(ISSUE)
    assert failed.value.retry_after == 120


# --- what GitHub itself calls temporary (spec 004, FR-007) -------------------------


def unavailable(hub, read=lambda hub: hub.issue(ISSUE)):
    with pytest.raises(transport.Unavailable) as failed:
        read(hub)
    return failed.value


@pytest.mark.parametrize("failure, reason, temporary", [
    ({"status": 503}, "unavailable", True),                       # with no Retry-After
    ({"status": 500}, "unavailable", True),
    ({"status": 429}, "unavailable", True),
    ({"status": 403, "headers": {"x-ratelimit-remaining": "0"}}, "unavailable", True),
    ({"status": 403, "headers": {"retry-after": "5"}}, "unavailable", True),
    ({"status": 403}, "forbidden", False),                        # an ordinary refusal
    ({"status": 401}, "no_identity", False),
    ({"status": 410}, "forbidden", False),
    ({"timeout": True}, "unavailable", False),                    # no answer is not GitHub saying so
])
def test_a_failed_read_says_whether_github_called_it_temporary(hub, github, failure, reason, temporary):
    github.fail(on=f"GET /repos/{SLUG}/issues/{ISSUE}", **failure)
    failed = unavailable(hub)
    assert (failed.reason, failed.temporary) == (reason, temporary)
    assert ERROR_TEXT not in repr(failed) + repr(vars(failed))


@pytest.mark.parametrize("on, failure, temporary", [
    ("/installation", {"status": 502}, True),
    ("/installation", {"status": 429}, True),
    ("/access_tokens", {"status": 503}, True),
    ("/access_tokens", {"status": 403, "headers": {"x-ratelimit-remaining": "0"}}, True),
    ("/installation", {"status": 404}, False),
    ("/installation", {"timeout": True}, False),
    ("/access_tokens", {"status": 403}, False),
    ("/access_tokens", {"timeout": True}, False),
])
def test_a_failure_while_the_app_sets_itself_up_carries_the_same(hub, github, on, failure, temporary):
    github.fail(on=on, **failure)
    failed = unavailable(hub)
    assert failed.temporary is temporary
    assert ERROR_TEXT not in repr(failed) + repr(vars(failed))


def test_time_running_out_here_is_not_github_saying_anything(hub, github, clock, monkeypatch):
    send = github.send

    def slow(method, url, headers, body, timeout):
        clock.advance(60)  # every call takes longer than a connection has in all
        return send(method, url, headers, body, timeout)

    monkeypatch.setattr(hub.app, "send", slow)
    failed = unavailable(hub)
    assert (failed.reason, failed.temporary) == ("unavailable", False)
    assert github.asked() == [f"GET /repos/{SLUG}/installation"]  # and no call was made after time ran out


def test_every_other_read_carries_it_too_and_is_otherwise_as_it_was(hub, github):
    github.fail(on="page=1", status=503)
    failed = unavailable(hub, lambda hub: hub.issues())
    assert (failed.reason, failed.temporary, failed.retry_after) == ("unavailable", True, None)
    assert transport.Unavailable("unavailable").temporary is False
    assert transport.Unavailable("unavailable", 3).retry_after == 3


# --- opening one issue --------------------------------------------------------------


def test_an_issue_that_is_there_and_is_an_issue_opens(hub, github):
    opening = hub.open_issue(ISSUE)
    assert (opening.number, opening.outcome, opening.opened) == (ISSUE, transport.OPENED, True)
    assert github.reads() == [f"/issues/{ISSUE}"]


@pytest.mark.parametrize("number, arrange, outcome", [
    (999, lambda hub: None, transport.NOT_OPENED),
    (PLAN_PULL, lambda hub: None, transport.NOT_OPENED),          # a pull request, at an issue's address
    (ISSUE, lambda hub: hub.fail(on=f"/issues/{ISSUE}", status=403), transport.NOT_OPENED),
    (ISSUE, lambda hub: hub.fail(on=f"/issues/{ISSUE}", timeout=True), transport.NOT_OPENED),
    (ISSUE, lambda hub: hub.answer(f"GET /repos/{SLUG}/issues/{ISSUE}", {"number": ISSUE}), transport.NOT_OPENED),
    (ISSUE, lambda hub: hub.answer(f"GET /repos/{SLUG}/issues/{ISSUE}", {"id": 5007, "number": 8}), transport.NOT_OPENED),
    (ISSUE, lambda hub: hub.fail(on=f"/issues/{ISSUE}", status=503), transport.TEMPORARILY_UNAVAILABLE),
    (ISSUE, lambda hub: hub.fail(on=f"/issues/{ISSUE}", status=429), transport.TEMPORARILY_UNAVAILABLE),
    (ISSUE, lambda hub: hub.fail(on="/installation", status=500), transport.TEMPORARILY_UNAVAILABLE),
])
def test_an_issue_that_does_not_open_is_one_of_two_outcomes_and_is_asked_for_once(hub, github, number, arrange,
                                                                                 outcome):
    arrange(github)
    opening = hub.open_issue(number)
    assert (opening.number, opening.outcome, opening.opened) == (number, outcome, False)
    assert github.reads() in ([f"/issues/{number}"], [])  # one read, or none when the app could not start
    assert ERROR_TEXT not in repr(opening)


def test_a_list_is_all_of_it_or_nothing(hub, github):
    for number in range(100, 100 + 150):
        github.add_issue(number, body="")
    assert len(hub.issues()) == 151  # every page, and the pull request left out
    github.fail(on="page=2", status=502)
    with pytest.raises(transport.Unavailable):
        hub.issues()


def test_a_commit_is_made_without_moving_a_branch_and_a_branch_moves_only_forward(hub, github):
    main = hub.branch_head("main")
    made = hub.create_commit(main, "Implement T001", {"src/cart.py": b"TOTAL = 1\n", "README.md": None})
    assert github.branches == {"main": main}
    hub.create_branch("feature/x", main)
    hub.advance_branch("feature/x", made)
    assert github.files("feature/x")["src/cart.py"] == "TOTAL = 1\n"
    assert "README.md" not in github.files("feature/x")
    assert github.commits[made]["author"] == BOT
    # A commit that does not follow the branch's head is refused: nothing is forced.
    other = hub.create_commit(main, "Another", {"a.txt": b"a"})
    with pytest.raises(transport.Refused):
        hub.advance_branch("feature/x", other)
    assert github.branches["feature/x"] == made


def test_the_default_branch_and_workflow_files_are_refused_before_github_is_asked(hub, github):
    main = hub.branch_head("main")
    before = github.writes()
    with pytest.raises(transport.Refused) as refused:
        hub.create_commit(main, "x", {".github/workflows/ci.yml": b"on: push\n"})
    assert refused.value.reason == "workflow_file"
    for write in (hub.create_branch, hub.advance_branch):
        with pytest.raises(transport.Refused) as refused:
            write("main", main)
        assert refused.value.reason == "default_branch"
    assert github.writes() == before


def test_a_write_with_no_answer_is_uncertain_and_a_refusal_is_not(hub, github):
    github.fail(on="POST /repos/ExampleOrg/shop/issues/7/comments", timeout=True, applied=True)
    with pytest.raises(transport.Uncertain):
        hub.post_comment(ISSUE, "started")
    assert len(github.issue_comments(ISSUE)) == 1  # it was posted, and the answer was lost
    github.fail(on="POST /repos/ExampleOrg/shop/issues/7/comments", status=403)
    with pytest.raises(transport.Refused):
        hub.post_comment(ISSUE, "started")


def test_what_a_person_may_do_comes_with_github_s_own_id_for_them(hub):
    assert hub.permission(WRITER["login"]) == {"permission": "write", "user_id": WRITER["id"]}
    assert hub.permission("nobody")["permission"] == "none"


def test_the_checkout_is_fetched_without_the_token(hub, github, monkeypatch):
    seen = []
    send = github.send

    def spy(method, url, headers, body, timeout):
        seen.append((url, headers.get("Authorization")))
        return send(method, url, headers, body, timeout)

    monkeypatch.setattr(hub.app, "send", spy)
    archive = hub.checkout(hub.branch_head("main"))
    assert archive[:2] == b"\x1f\x8b"
    assert seen[-1][0].startswith("https://codeload.github.test/") and seen[-1][1] is None
    assert ORG in seen[-1][0]
