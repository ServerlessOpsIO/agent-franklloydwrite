"""Unit tests for acting on GitHub as the agent's app. Nothing here contacts GitHub or AWS."""

import base64
import logging

import jwt
import pytest
from cryptography.hazmat.primitives import serialization

from common.github import app as github_app
from fake_github import (ERROR_TEXT, SHARED_CLIENT_ID, SHARED_KEY_ARN, Clock, Deployment, FakeGitHub, FakeSecrets,
                         app_for, key_pem)
from common.github.app import Failed


@pytest.fixture
def github():
    hub = FakeGitHub()
    hub.add("billing")
    yield hub
    hub.check()


@pytest.fixture
def clock():
    return Clock()


def public_key():
    key = serialization.load_pem_private_key(key_pem().encode(), password=None)
    return key.public_key()


def reason(call):
    with pytest.raises(Failed) as caught:
        call()
    assert ERROR_TEXT not in str(caught.value)
    assert caught.value.args == (caught.value.reason,)
    return caught.value.reason


# --- set up or not ------------------------------------------------------------


def test_publishing_is_set_up_only_when_both_settings_are_present(monkeypatch):
    monkeypatch.delenv(github_app.ENV_CLIENT_ID, raising=False)
    monkeypatch.delenv(github_app.ENV_KEY_SECRET, raising=False)
    assert github_app.set_up() is False
    monkeypatch.setenv(github_app.ENV_CLIENT_ID, "Iv23")
    assert github_app.set_up() is False
    monkeypatch.setenv(github_app.ENV_KEY_SECRET, "arn:secret")
    assert github_app.set_up() is True


def test_without_its_settings_the_app_asks_secrets_manager_nothing():
    secrets = FakeSecrets(key_pem())
    app = github_app.App("ExampleOrg", client_id="", secret_id="", secrets=secrets)
    assert app.set_up is False
    assert reason(app.key) == "not_set_up"
    assert secrets.reads == 0


# --- the key and the proof ----------------------------------------------------


def test_the_proof_is_signed_as_github_asks(github, clock):
    app = app_for(github, clock)
    claims = jwt.decode(app.proof(), public_key(), algorithms=["RS256"],
                        options={"verify_exp": False, "verify_iat": False})
    assert claims["iss"] == "Iv23liCLIENTID"
    assert claims["iat"] == int(clock.now) - 60
    assert 0 < claims["exp"] - int(clock.now) <= 600
    assert jwt.get_unverified_header(app.proof())["alg"] == "RS256"


@pytest.mark.parametrize("held", [
    key_pem,
    lambda: base64.b64encode(key_pem().encode()).decode(),
    lambda: "  " + base64.b64encode(key_pem().encode()).decode() + "\n",
])
def test_the_key_may_be_pem_or_base64_of_pem(github, held):
    app = app_for(github, secret=held())
    jwt.decode(app.proof(), public_key(), algorithms=["RS256"],
               options={"verify_exp": False, "verify_iat": False})


@pytest.mark.parametrize("held", ["not a key", "aGVsbG8gd29ybGQ=", "-----BEGIN CERTIFICATE-----\nabc"])
def test_a_key_that_is_not_a_key_is_no_identity(github, held):
    assert reason(app_for(github, secret=held).proof) == "no_identity"


def test_a_key_that_cannot_be_read_is_no_identity(github):
    app = app_for(github)
    app._secrets.value = None
    assert reason(app.proof) == "no_identity"


def test_the_key_is_read_once_in_five_minutes(github, clock):
    app = app_for(github, clock)
    app.proof()
    clock.now += 299
    app.proof()
    assert app._secrets.reads == 1
    clock.now += 2
    app.proof()
    assert app._secrets.reads == 2


# --- the token ----------------------------------------------------------------


def test_the_token_is_narrowed_to_one_repository_and_three_permissions(github):
    app_for(github).open("billing").connect()
    assert github.token_requests == [{
        "repositories": ["billing"],
        "permissions": {"contents": "write", "pull_requests": "write", "metadata": "read"},
    }]


def test_a_deployment_s_app_is_made_from_its_two_settings_and_asks_for_the_same(github, clock, monkeypatch):
    deployed = Deployment(monkeypatch, github, clock)
    app = github_app.app("ExampleOrg")
    app.open("billing").connect()
    assert (app.client_id, app.secret_id) == (SHARED_CLIENT_ID, SHARED_KEY_ARN)
    assert deployed.secrets.asked == [SHARED_KEY_ARN]
    deployed.check_one_app()
    assert github.token_requests == [{
        "repositories": ["billing"],
        "permissions": {"contents": "write", "pull_requests": "write", "metadata": "read"},
    }]


@pytest.mark.parametrize("arrange, expected, asked", [
    (lambda hub: hub.add("open", public=True, installed=False), "not_installed", 0),
    (lambda hub: hub.add("open", installed=False), "not_visible", 0),
    (lambda hub: (hub.add("open"), hub.fail(403, on="/access_tokens")), "cannot_write", 0),
    (lambda hub: (hub.add("open"), hub.fail(422, on="/access_tokens")), "cannot_write", 0),
    (lambda hub: (hub.add("open"), hub.fail(403, on="GET /repos/ExampleOrg/open/git")), "cannot_write", 1),
])
def test_a_refusal_is_final_and_no_other_app_or_wider_token_is_tried(github, clock, monkeypatch, arrange, expected,
                                                                     asked):
    deployed = Deployment(monkeypatch, github, clock)
    arrange(github)
    repo = github_app.app("ExampleOrg").open("open")
    assert reason(lambda: repo.get("/git/ref/heads/main")) == expected
    deployed.check_one_app()
    assert len([path for _, path, _ in github.calls if path.endswith("/installation")]) == 1
    assert len([path for _, path, _ in github.calls if path.endswith("/access_tokens")]) <= 1
    assert github.token_requests == asked * [{
        "repositories": ["open"],
        "permissions": {"contents": "write", "pull_requests": "write", "metadata": "read"},
    }]
    assert github.writes() == []


def test_a_token_is_kept_until_five_minutes_before_it_expires(github, clock):
    app = app_for(github, clock)
    app.open("billing").connect()
    app.open("Billing").connect()
    assert len(github.token_requests) == 1

    app._tokens["billing"] = (app._tokens["billing"][0], "dee[bot]", clock.now + 299)
    app.open("billing").connect()
    assert len(github.token_requests) == 2


def test_the_apps_account_name_comes_from_github(github):
    assert app_for(github).open("billing").connect().bot == "dee[bot]"


def test_calls_carry_the_token_and_follow_no_redirect(github):
    repo = app_for(github).open("billing")
    status, about = repo.get("")
    assert (status, about["name"]) == (200, "billing")
    github.fail(301, on="GET /repos/ExampleOrg/billing")
    assert reason(lambda: repo.get("")) == "moved"


# --- each failure is one key --------------------------------------------------


def test_a_public_repository_without_the_app_is_not_installed(github):
    github.add("open", public=True, installed=False)
    assert reason(app_for(github).open("open").connect) == "not_installed"


def test_a_private_repository_without_the_app_and_a_missing_one_read_the_same(github):
    github.add("hidden", installed=False)
    assert reason(app_for(github).open("hidden").connect) == "not_visible"
    assert reason(app_for(github).open("no-such").connect) == "not_visible"


def test_a_suspended_installation(github):
    github.add("paused", suspended=True)
    assert reason(app_for(github).open("paused").connect) == "suspended"


def test_a_moved_repository(github):
    github.add("renamed", moved=True)
    assert reason(app_for(github).open("renamed").connect) == "moved"


@pytest.mark.parametrize("status, headers, on, expected", [
    (401, {}, "/installation", "no_identity"),
    (401, {}, "/access_tokens", "no_identity"),
    (403, {"x-ratelimit-remaining": "0"}, "/installation", "unavailable"),
    (403, {"retry-after": "30"}, "/access_tokens", "unavailable"),
    (429, {}, "/installation", "unavailable"),
    (500, {}, "/installation", "unavailable"),
    (503, {}, "/access_tokens", "unavailable"),
    (403, {}, "/access_tokens", "cannot_write"),
    (422, {}, "/access_tokens", "cannot_write"),
])
def test_what_github_answers_becomes_one_key(github, status, headers, on, expected):
    github.fail(status, on=on, headers=headers)
    assert reason(app_for(github).open("billing").connect) == expected


@pytest.mark.parametrize("status, headers, expected", [
    (401, {}, "no_identity"),
    (403, {}, "cannot_write"),
    (403, {"x-ratelimit-remaining": "0"}, "unavailable"),
    (429, {}, "unavailable"),
    (502, {}, "unavailable"),
    (404, {}, "not_visible"),
    (302, {}, "moved"),
])
def test_a_call_about_the_repository_becomes_one_key(github, status, headers, expected):
    repo = app_for(github).open("billing").connect()
    github.fail(status, on="GET /repos/ExampleOrg/billing", headers=headers)
    assert reason(lambda: repo.get("")) == expected


# --- what GitHub itself called temporary (spec 004) -------------------------------


def failed(call):
    with pytest.raises(Failed) as caught:
        call()
    assert ERROR_TEXT not in str(caught.value) + repr(vars(caught.value))
    assert caught.value.args == (caught.value.reason,)  # the reason is still all that is said
    return caught.value


@pytest.mark.parametrize("status, headers, on, temporary", [
    (500, {}, "/installation", True),
    (503, {}, "/installation", True),                    # with no Retry-After
    (429, {}, "/installation", True),
    (403, {"x-ratelimit-remaining": "0"}, "/installation", True),
    (502, {}, "/access_tokens", True),
    (403, {"retry-after": "30"}, "/access_tokens", True),
    (401, {}, "/installation", False),
    (403, {}, "/installation", False),                   # an ordinary refusal
    (403, {}, "/access_tokens", False),
    (422, {}, "/access_tokens", False),
])
def test_a_failure_to_set_up_says_whether_github_called_it_temporary(github, status, headers, on, temporary):
    github.fail(status, on=on, headers=headers)
    assert failed(app_for(github).open("billing").connect).temporary is temporary


@pytest.mark.parametrize("status, headers, temporary", [
    (502, {}, True), (429, {}, True), (403, {"x-ratelimit-remaining": "0"}, True),
    (403, {}, False), (404, {}, False), (401, {}, False), (302, {}, False),
])
def test_a_failed_call_about_the_repository_says_it_too(github, status, headers, temporary):
    repo = app_for(github).open("billing").connect()
    github.fail(status, on="GET /repos/ExampleOrg/billing", headers=headers)
    assert failed(lambda: repo.get("")).temporary is temporary


def test_no_answer_and_no_time_left_are_not_github_saying_anything(github, clock):
    for on in ("/installation", "/access_tokens"):
        github.fail(timeout=True, on=on)
        assert failed(app_for(github).open("billing").connect).temporary is False
    repo = app_for(github, clock).open("billing").connect()
    github.fail(timeout=True, on="GET /repos/ExampleOrg/billing")
    assert failed(lambda: repo.get("")).temporary is False
    clock.now += 45
    assert failed(lambda: repo.get("")).temporary is False


def test_the_other_reasons_are_never_temporary_and_a_failure_made_as_before_is_not(github):
    github.add("elsewhere", installed=False)
    github.add("stopped", suspended=True)
    for name in ("elsewhere", "stopped", "nothing-here"):
        assert failed(app_for(github).open(name).connect).temporary is False
    assert Failed("unavailable").temporary is False
    assert Failed("exists", link="https://example.test", detail="open").temporary is False


def test_a_call_that_gets_no_answer_is_unavailable(github):
    repo = app_for(github).open("billing").connect()
    github.fail(timeout=True, on="GET /repos/ExampleOrg/billing")
    assert reason(lambda: repo.get("")) == "unavailable"


def test_a_status_the_caller_accepts_is_returned(github):
    repo = app_for(github).open("billing")
    status, _ = repo.get("/git/ref/heads/nothing-here", accept=(200, 404))
    assert status == 404


# --- time, and the space between writes ---------------------------------------


def test_each_call_has_ten_seconds_and_less_when_little_time_is_left(github, clock):
    timeouts = []
    send = github.send
    github.send = lambda method, url, headers, body, timeout: (
        timeouts.append(timeout), send(method, url, headers, body, timeout))[1]
    repo = app_for(github, clock).open("billing")
    repo.get("")
    clock.now += 41
    repo.get("")
    assert timeouts[0] == 10 and timeouts[-1] == pytest.approx(4)


def test_a_publication_that_runs_out_of_time_makes_no_further_call(github, clock):
    repo = app_for(github, clock).open("billing").connect()
    made = len(github.calls)
    clock.now += 45
    assert reason(lambda: repo.get("")) == "unavailable"
    assert reason(lambda: repo.write("POST", "/git/refs", {}, accept=(201,))) == "unavailable"
    assert len(github.calls) == made


def test_writes_wait_a_second_after_the_last_write(github, clock):
    repo = app_for(github, clock).open("billing")
    _, ref = repo.get("/git/ref/heads/main")
    sha = ref["object"]["sha"]
    repo.write("POST", "/git/refs", {"ref": "refs/heads/one", "sha": sha}, accept=(201,))
    assert clock.slept == []
    repo.write("POST", "/git/refs", {"ref": "refs/heads/two", "sha": sha}, accept=(201,))
    assert clock.slept == [pytest.approx(1)]
    clock.now += 5
    repo.write("POST", "/git/refs", {"ref": "refs/heads/three", "sha": sha}, accept=(201,))
    assert len(clock.slept) == 1


# --- nothing secret is said or logged -----------------------------------------


def test_no_key_token_or_error_text_reaches_a_log_or_an_exception(github, caplog):
    caplog.set_level(logging.DEBUG)
    app = app_for(github)
    repo = app.open("billing").connect()
    token = next(iter(github.tokens))
    key_line = key_pem().splitlines()[1]

    problems = []
    for status in (401, 403, 404, 422, 500):
        github.fail(status, on="GET /repos/ExampleOrg/billing")
        with pytest.raises(Failed) as caught:
            repo.get("")
        problems.append(caught.value)
    app._secrets.value = None
    app._key = None
    with pytest.raises(Failed) as caught:
        app.proof()
    problems.append(caught.value)

    said = caplog.text + "".join(repr(p) + str(p) + repr(p.__cause__) + repr(p.__context__)
                                 for p in problems)
    for secret in (token, key_line, ERROR_TEXT, "SECRET-ERROR-TEXT", "Bearer"):
        assert secret not in said
