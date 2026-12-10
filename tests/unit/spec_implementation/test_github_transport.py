"""The workflow's own way to GitHub: what it may ask, and how an answer is read."""

import json
from pathlib import Path

import pytest

from common.github import app as publisher_app
from common.spec_implementation import github as transport
from conftest import BOT, ISSUE, ORG, REPO, SPEC_DIR, WRITER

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


def test_the_manifest_asks_for_exactly_what_the_workflow_uses():
    manifest = json.loads((ROOT / "apps/github/implementation-manifest.json").read_text())
    assert manifest["default_permissions"] == transport.PERMISSIONS
    assert manifest["public"] is False and manifest["default_events"] == []
    for never in ("workflows", "administration", "actions"):
        assert never not in manifest["default_permissions"]
    # The supporting app carries the agent's name with its role, and links straight to the project.
    assert manifest["name"] == "FrankLloydWrite Implementer"
    assert manifest["hook_attributes"]["active"] is False
    assert manifest["url"] == manifest["hook_attributes"]["url"] == (
        "https://github.com/ServerlessOpsIO/agent-franklloydwrite")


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


def test_the_repositories_a_deployment_approves():
    assert transport.approved(" ExampleOrg/Shop, exampleorg/tools ,") == {"exampleorg/shop", "exampleorg/tools"}
    assert transport.approved("") == set()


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
