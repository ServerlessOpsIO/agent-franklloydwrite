"""The workflow's own way to GitHub: what it may ask, and how an answer is read."""

import time
from types import SimpleNamespace

import pytest

from common.github import app as publisher_app
from common.spec_implementation import BLOCKED, state
from common.spec_implementation import github as transport
from conftest import (BOT, ERROR_TEXT, ISSUE, ORG, PLAN_PULL, REPO, SLUG, SPEC_DIR, WRITER, FakeGitHub, Owners,
                      planned, work_on)


@pytest.fixture
def hub(app):
    return transport.GitHub(app, SLUG)


# What the coordinator's token may do, written out: it does not follow what the app is granted.
WRITE_PROFILE = {"contents": "write", "pull_requests": "write", "issues": "write",
                 "checks": "read", "statuses": "read", "metadata": "read"}


def test_the_app_asks_for_its_own_rights_and_the_publisher_s_are_as_they_were(hub, github):
    hub.about()
    assert github.token_requests == [{"repositories": [REPO], "permissions": WRITE_PROFILE}]
    assert publisher_app.PERMISSIONS == {"contents": "write", "pull_requests": "write", "metadata": "read"}
    assert publisher_app.App.permissions is publisher_app.PERMISSIONS


# --- the coordinator as a deployment makes it (spec 005) ----------------------------


@pytest.fixture
def deployed(monkeypatch, github, table, clock):
    """What the agent is deployed with, and its own factory of the workflow that a wake-up uses."""
    import implementation
    from fake_github import Deployment
    from common.spec_implementation import dispatch
    clock.now = time.time()  # the workflow a deployment makes reads the real time
    deployment = Deployment(monkeypatch, github, clock)
    monkeypatch.delenv("GITHUB_ORG", raising=False)  # whose repository it is comes from the request
    monkeypatch.setenv("SPEC_IMPLEMENTATION_TABLE", "records")
    monkeypatch.setattr(state, "DynamoTable", lambda name: table)
    monkeypatch.setattr(implementation, "_worker", None)
    deployment.build = lambda: implementation.worker(SimpleNamespace)  # an attempt is played, where there is one
    deployment.tick = dispatch.tick
    return deployment


def test_the_coordinator_is_the_shared_app_with_its_own_token_for_one_repository(deployed, github):
    wired = deployed.build()
    assert type(wired.app) is transport.ImplementationApp and wired.app.set_up
    hub = transport.GitHub(wired.app, SLUG)
    hub.about()
    deployed.check_one_app()
    assert github.token_requests == [{"repositories": [REPO], "permissions": WRITE_PROFILE}]
    # Who the app is comes from GitHub's answer about the installation, and from no name kept here.
    assert hub.bot == BOT


def test_the_retired_settings_are_no_app_at_all(deployed, github, monkeypatch):
    from fake_github import RETIRED
    for name in ("GITHUB_APP_CLIENT_ID", "GITHUB_APP_KEY_SECRET_ARN"):
        monkeypatch.delenv(name)
    for name in RETIRED:
        monkeypatch.setenv(name, "Iv23liRETIRED")
    for made in (transport.ImplementationApp(), transport.ReadingApp()):
        assert not made.set_up
        with pytest.raises(transport.Unavailable) as failed:
            transport.GitHub(made, SLUG).about()
        assert failed.value.reason == "not_set_up"
    assert github.calls == [] and deployed.secrets.asked == []


@pytest.mark.parametrize("on, reason", [("/installation", "not_visible"), ("/access_tokens", "cannot_write")])
def test_a_write_the_app_is_denied_is_refused_and_no_other_app_or_token_is_tried(deployed, github, on, reason):
    hub = transport.GitHub(deployed.build().app, SLUG)
    github.fail(on=on, status=404 if on == "/installation" else 403)
    with pytest.raises(transport.Refused) as refused:
        hub.post_comment(ISSUE, "started")
    assert refused.value.reason == reason
    deployed.check_one_app()
    assert github.writes() == [] and github.token_requests == []
    assert len([call for call in github.asked() if call.endswith("/access_tokens")]) <= 1


@pytest.mark.parametrize("denied, step, made", [
    (f"POST /repos/{SLUG}/git/refs", "branch", ["/git/refs"]),
    (f"POST /repos/{SLUG}/issues/{ISSUE}/comments", "start_comment", ["/git/refs", f"/issues/{ISSUE}/comments"]),
])
def test_a_required_step_github_denies_goes_no_further(deployed, github, requester, denied, step, made):
    from conftest import FakeRunner, Notices
    wired = deployed.build()
    wired.executor, wired.notify = FakeRunner(github, lambda: wired), Notices()
    assert work_on(wired, requester).code == "queued"
    github.fail(on=denied, status=403)
    deployed.tick(wired)

    run = wired.store.load(1001, SPEC_DIR)
    assert (run.state, run.blocker["step"], run.blocker["reason"]) == (BLOCKED, step, "refused")
    assert wired.executor.launched == [] and github.open_pulls() == []
    # The refused write was the last one, it was sent once, and every token asked for was the same.
    assert [path[len(f"/repos/{SLUG}"):] for _, path in github.writes()] == made
    deployed.check_one_app()
    assert github.token_requests and all(
        asked == {"repositories": [REPO], "permissions": WRITE_PROFILE} for asked in github.token_requests)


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


def test_the_files_a_pull_request_changed_are_all_of_them_and_a_renamed_one_counts_twice(hub, github):
    github.add_pull(40, head="plan/a", merged=True, files=[f"src/{n}.py" for n in range(250)] + [
        ("specs/old/spec.md", "specs/new/spec.md")])
    found = hub.pull_files(40)
    assert len(found) == 252 and {"src/0.py", "src/249.py", "specs/old/spec.md", "specs/new/spec.md"} <= set(found)
    assert github.reads().count("/pulls/40/files") == 3


@pytest.mark.parametrize("failure", [{"status": 503}, {"status": 404}, {"timeout": True}, {"status": 503, "after": 1}])
def test_files_that_could_not_all_be_read_are_not_given(hub, github, failure):
    github.add_pull(40, head="plan/a", merged=True, files=[f"src/{n}.py" for n in range(150)])
    github.fail(on="/pulls/40/files", times=50, **failure)
    with pytest.raises(transport.Unavailable):
        hub.pull_files(40)


@pytest.mark.parametrize("answer", [{"message": "x"}, ["a path"], [{"status": "modified"}], [{"filename": 3}],
                                    [{"filename": "a", "previous_filename": 3}]])
def test_an_answer_that_is_not_a_list_of_files_is_not_taken_for_one(hub, github, answer):
    github.answer(f"GET /repos/{SLUG}/pulls/40/files", answer)
    with pytest.raises(transport.Unavailable):
        hub.pull_files(40)


def test_as_many_files_as_github_will_list_may_not_be_all_of_them(hub, github, monkeypatch):
    monkeypatch.setattr(transport, "MAX_PULL_FILES", 120)
    github.add_pull(40, head="plan/a", merged=True, files=[f"src/{n}.py" for n in range(119)])
    assert len(hub.pull_files(40)) == 119
    github.pulls[40]["files"].append("specs/another/spec.md")
    with pytest.raises(transport.Unavailable) as failed:
        hub.pull_files(40)
    assert failed.value.reason == "incomplete"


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


# --- whose repository it is (spec 007) ----------------------------------------------


@pytest.fixture
def theirs(clock):
    """A repository of another owner that has the same name."""
    hub = planned(FakeGitHub(clock, org="Acme", repo_id=2002, installation=5151))
    yield hub
    hub.check_rules()


@pytest.fixture
def both(app, github, theirs, monkeypatch):
    monkeypatch.setattr(app, "send", Owners(github, theirs).send)
    return transport.GitHub(app, SLUG), transport.GitHub(app, "Acme/shop")


def test_the_same_name_under_two_owners_is_two_repositories_with_a_token_each(both, github, theirs):
    ours, other = both
    assert (ours.about()["id"], other.about()["id"]) == (1001, 2002)
    other.post_comment(ISSUE, "for them")
    assert github.issue_comments(ISSUE) == [] and len(theirs.issue_comments(ISSUE)) == 1
    for hub in (github, theirs):
        assert hub.token_requests == [{"repositories": ["shop"], "permissions": WRITE_PROFILE}]
    assert not set(github.tokens) & set(theirs.tokens)


def test_the_pull_requests_of_a_branch_are_looked_for_under_the_repository_s_own_owner(both, github, theirs):
    theirs.push("feature/x", {"a.txt": "a"})
    theirs.add_pull(31, head="feature/x")
    ours, other = both
    assert [pull["number"] for pull in other.open_pulls("feature/x")] == [31] and ours.open_pulls("feature/x") == []
    [asked] = [path for _, path, _ in theirs.calls if path.startswith("/repos/Acme/shop/pulls?")]
    assert "head=Acme%3Afeature%2Fx" in asked


def test_a_repository_is_one_however_it_is_spelled_and_is_then_called_what_github_calls_it(app, github):
    hub = transport.GitHub(app, "exampleorg/SHOP")
    assert hub.about()["slug"] == SLUG and hub.slug == SLUG
    transport.GitHub(app, SLUG).about()
    assert len(github.token_requests) == 1
    hub.open_pulls("feature/x")
    assert f"head={ORG}%3Afeature" in github.calls[-1][1]


@pytest.mark.parametrize("said", [
    {"id": 1001, "full_name": "ExampleOrg/store", "default_branch": "main"},   # another repository
    {"id": 1001, "full_name": "Acme/shop", "default_branch": "main"},          # another owner's
    {"id": None, "full_name": SLUG, "default_branch": "main"},
    {"id": True, "full_name": SLUG, "default_branch": "main"},
    {"full_name": SLUG, "default_branch": "main"},
    {"id": 1001}, [], None,
])
def test_an_answer_that_is_not_about_the_repository_asked_for_is_not_used(hub, github, said):
    github.answer(f"GET /repos/{SLUG}", said)
    assert unavailable(hub, lambda hub: hub.about()).temporary is False
    assert hub.slug == SLUG


def test_a_repository_that_moved_is_not_followed(hub, github):
    github.fail(on=f"GET /repos/{SLUG}", status=301, after=1, headers={"location": "https://api.github.com/x"})
    assert unavailable(hub, lambda hub: hub.about()).reason == "moved"
    assert github.asked()[-1] == f"GET /repos/{SLUG}"


# --- denied for good, unavailable for now, or not there (spec 007) --------------------


@pytest.mark.parametrize("failure, reason, denied", [
    ({"status": 401}, "no_identity", True),
    ({"status": 403}, "forbidden", True),
    ({"status": 404}, "not_visible", True),                       # a list is never simply not there
    ({"status": 410}, "forbidden", True),
    ({"status": 301}, "moved", True),
    ({"status": 409}, "forbidden", False),                        # nothing GitHub said about access
    ({"status": 429}, "unavailable", False),
    ({"status": 403, "headers": {"retry-after": "5"}}, "unavailable", False),
    ({"status": 503}, "unavailable", False),
    ({"timeout": True}, "unavailable", False),
])
def test_a_read_that_was_denied_is_told_from_one_that_failed(hub, github, failure, reason, denied):
    github.fail(on=f"GET /repos/{SLUG}/issues?", **failure)
    failed = unavailable(hub, lambda hub: hub.issues())
    assert (failed.reason, isinstance(failed, transport.Denied)) == (reason, denied)
    assert ERROR_TEXT not in repr(failed) + repr(vars(failed))


@pytest.mark.parametrize("on, failure, denied", [
    ("/installation", {"status": 404}, True),
    ("/installation", {"status": 403}, True),
    ("/access_tokens", {"status": 422}, True),                    # the rights asked for were not granted
    ("/access_tokens", {"status": 403}, True),
    ("/access_tokens", {"status": 503}, False),
    ("/installation", {"timeout": True}, False),
])
def test_an_app_that_is_denied_a_token_is_denied_and_asks_for_no_other(hub, github, on, failure, denied):
    github.fail(on=on, **failure)
    assert isinstance(unavailable(hub), transport.Denied) is denied
    asked = github.asked()
    assert asked.count("POST /app/installations/4242/access_tokens") <= 1
    assert asked.count(f"GET /repos/{SLUG}/installation") == 1 and github.reads() == []


def test_a_suspended_app_is_denied_and_a_key_that_could_not_be_fetched_is_not(hub, github, app):
    github.answer(f"GET /repos/{SLUG}/installation", {"id": 4242, "app_slug": "x", "suspended_at": "2026-01-01"})
    failed = unavailable(hub)
    assert failed.reason == "suspended" and isinstance(failed, transport.Denied)
    app._secrets.value, app._key = None, None  # AWS did not give it just now: GitHub denied nothing
    assert not isinstance(unavailable(hub), transport.Denied)


def test_what_may_not_be_there_is_still_none(hub):
    assert hub.issue(999) is None and hub.branch_head("no-such") is None and hub.pull(999) is None


def test_no_call_is_ever_made_without_the_app(hub, github, monkeypatch):
    held, send = [], github.send
    monkeypatch.setattr(hub.app, "send", lambda method, url, headers, body, timeout: (
        held.append(headers.get("Authorization")), send(method, url, headers, body, timeout))[1])
    for gone in (False, True):
        github.gone = gone
        transport.GitHub(hub.app, SLUG).open_issue(ISSUE)
        hub.app._tokens.clear()
    assert len(held) == 4 and all(value and value.startswith("Bearer ") for value in held)


def test_a_token_that_was_denied_is_not_kept_and_the_next_asks_for_the_same_rights(hub, github):
    hub.about()
    github.fail(on=f"GET /repos/{SLUG}/issues/{ISSUE}", status=401)
    assert isinstance(unavailable(hub), transport.Denied) and len(github.token_requests) == 1  # it is not tried again
    assert hub.issue(ISSUE)["number"] == ISSUE
    assert github.token_requests == [{"repositories": [REPO], "permissions": WRITE_PROFILE}] * 2


def test_another_repository_s_answer_is_a_denial(hub, github):
    github.answer(f"GET /repos/{SLUG}", {"id": 5, "full_name": "Acme/shop", "default_branch": "main"})
    failed = unavailable(hub, lambda hub: hub.about())
    assert isinstance(failed, transport.Denied) and failed.reason == "another_repository"


@pytest.mark.parametrize("on, read", [
    (f"/repos/{SLUG}/issues/{ISSUE}", lambda hub: hub.issue(ISSUE)), ("/access_tokens", lambda hub: hub.issue(ISSUE)),
    ("/tarball/", lambda hub: hub.checkout("a" * 40))])
def test_a_limit_github_names_only_in_words_is_for_now_and_no_denial(hub, github, monkeypatch, on, read):
    send = github.send

    def slowed(method, url, *rest):
        if on in url:
            return 403, {}, b'{"message": "You have exceeded a secondary rate limit. Please wait."}'
        return send(method, url, *rest)
    monkeypatch.setattr(hub.app, "send", slowed)
    failed = unavailable(hub, read)
    assert not isinstance(failed, transport.Denied) and failed.temporary is True
    assert "secondary" not in repr(failed) + repr(vars(failed))


def test_an_absence_is_settled_only_while_the_repository_is_still_to_be_seen(hub, github):
    assert hub.settled(hub.pull(999)) is None and hub.settled("there") == "there"
    gone = hub.pull(999)
    github.gone = True
    with pytest.raises(transport.Denied):
        hub.settled(gone)
