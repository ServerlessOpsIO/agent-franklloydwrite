"""The scheduled wake-up: what it proves, what it can carry, and that nothing else passes for one."""

import asyncio
import json
from types import SimpleNamespace

import pytest

import implementation
import main
import common.spec_implementation as si
from common.spec_implementation import github as transport
from common.spec_implementation import identity, wakeup
from common.spec_implementation.notices import DELIVERED, UNDELIVERED, Outcome
from conftest import ISSUE_REQUEST, OVERRIDE, RESUME, SLUG, the_run

SECRET = b"a-wake-up-secret-of-at-least-32-bytes"
SESSION = "spec-implementation-tick-0123456789abcdef"


@pytest.fixture
def envelope(clock):
    return wakeup.envelope(SECRET, SESSION, clock())


def refused(payload, clock, session=SESSION, secret=SECRET):
    with pytest.raises(wakeup.Refused) as found:
        wakeup.verify(payload, session, secret, clock())
    return found.value.reason


def test_a_wake_up_made_for_this_session_is_taken(envelope, clock):
    assert wakeup.verify(envelope, SESSION, SECRET, clock()) is None  # it proves the caller, and says nothing
    clock.advance(wakeup.SECONDS)
    wakeup.verify(json.loads(json.dumps(envelope)), SESSION, SECRET, clock())


def test_a_wake_up_names_nothing_to_work_on(envelope):
    assert set(envelope) == {wakeup.FIELD}
    assert set(envelope[wakeup.FIELD]) == {"version", "purpose", "issuedAt", "nonce", "signature"}


def test_a_wake_up_is_good_for_a_short_time_and_one_session(envelope, clock):
    assert refused(envelope, clock, session="spec-implementation-tick-another-session-00") == "bad_signature"
    assert refused(envelope, clock, session=None) == "bad_signature"
    assert refused(envelope, clock, secret=b"y" * 40) == "bad_signature"
    clock.advance(wakeup.SECONDS + 1)
    assert refused(envelope, clock) == "expired"
    clock.advance(-2 * wakeup.SECONDS - 120)
    assert refused(envelope, clock) == "expired"  # nor one from the future


def test_without_a_secret_there_is_no_wake_up(envelope, clock):
    for nothing in (None, b""):
        assert refused(envelope, clock, secret=nothing) == "not_set_up"


@pytest.mark.parametrize("change", [
    {"purpose": "conversation"}, {"version": 2}, {"nonce": "another"}, {"issuedAt": 1_800_000_001},
    {"signature": "0" * 64},
])
def test_nothing_in_a_wake_up_can_be_changed(envelope, clock, change):
    envelope[wakeup.FIELD].update(change)
    assert refused(envelope, clock) in ("bad_signature", "wrong_purpose", "malformed")


@pytest.mark.parametrize("held", [None, "wake", 1, [], {}, {"purpose": wakeup.PURPOSE},
                                  {"version": 1, "purpose": wakeup.PURPOSE, "issuedAt": "now", "nonce": "n",
                                   "signature": "s"},
                                  {"version": True, "purpose": wakeup.PURPOSE, "issuedAt": 1, "nonce": "n",
                                   "signature": "s"}])
def test_a_wake_up_of_another_form_is_refused(clock, held):
    assert refused({wakeup.FIELD: held}, clock) == "malformed"


@pytest.mark.parametrize("more", [
    {"prompt": "sdd-implement ExampleOrg/shop#7"}, {"prompt": ""}, {"target": "ExampleOrg/shop:specs/x"},
    {"ingress": {"principal": "slack:T1:U1"}}, {"result": {"status": "validated_complete"}},
    {"resume": True}, {"actorId": "someone"},
])
def test_a_wake_up_cannot_bring_work_a_result_or_consent(envelope, clock, more):
    assert refused({**envelope, **more}, clock) == "malformed"
    inside = {wakeup.FIELD: {**envelope[wakeup.FIELD], **more}}
    assert refused(inside, clock) == "malformed"


def test_a_message_is_not_a_wake_up_and_a_person_s_assertion_is_not_one(clock):
    assert not wakeup.present({"prompt": "wakeup"}) and not wakeup.present("wakeup") and not wakeup.present(None)
    assert wakeup.present({wakeup.FIELD: None})  # it is never handled as a message, whatever it holds
    # An assertion about a person, signed with the very same secret, wakes nothing.
    ingress = identity.sign(SECRET, "slack:T1:U1", {"kind": "slack"}, SESSION, clock(), said="Proceed")
    assert refused({wakeup.FIELD: ingress}, clock) == "malformed"


def test_every_wake_up_is_its_own(clock):
    one, other = (wakeup.envelope(SECRET, SESSION, clock())[wakeup.FIELD] for _ in range(2))
    assert one["nonce"] != other["nonce"] and one["signature"] != other["signature"]


class Secrets:
    def __init__(self, held):
        self.held, self.read = held, []

    def get_secret_value(self, SecretId):
        self.read.append(SecretId)
        if SecretId not in self.held:
            raise RuntimeError(f"no such secret {SecretId}")
        return {"SecretString": self.held[SecretId]}


def test_the_wake_up_s_secret_is_its_own(monkeypatch, clock):
    identity.reset()
    client = Secrets({"arn:ingress": "i" * 40, "arn:wakeup": "w" * 40})
    monkeypatch.setenv(identity.ENV_SECRET, "arn:ingress")
    monkeypatch.delenv(wakeup.ENV_SECRET, raising=False)
    assert wakeup.secret(client, clock) is None and client.read == []
    monkeypatch.setenv(wakeup.ENV_SECRET, "arn:wakeup")
    assert wakeup.secret(client, clock) == b"w" * 40 and identity.secret(client, clock) == b"i" * 40
    assert wakeup.secret(client, clock) == b"w" * 40
    assert client.read == ["arn:wakeup", "arn:ingress"]  # each read once, and never taken for the other
    identity.reset()


def test_a_secret_too_short_to_be_one_is_none(monkeypatch, clock):
    identity.reset()
    monkeypatch.setenv(wakeup.ENV_SECRET, "arn:wakeup")
    assert wakeup.secret(Secrets({"arn:wakeup": "short"}), clock) is None
    assert wakeup.secret(Secrets({}), clock) is None


# --- at the agent ----------------------------------------------------------------


@pytest.fixture
def awake(workflow, monkeypatch, clock):
    """A deployment with the workflow on. The model and a conversation would fail the test."""
    monkeypatch.setenv(si.ENV_ENABLED, "true")
    monkeypatch.setattr(wakeup, "secret", lambda: SECRET)
    monkeypatch.setattr(implementation, "_worker", workflow)
    monkeypatch.setattr(implementation, "_workflow", None)
    monkeypatch.setattr(implementation.time, "time", clock)

    def never(*_, **__):
        raise AssertionError("a wake-up is never read as a message")
    monkeypatch.setattr(implementation, "route", never)
    monkeypatch.setattr(main, "_handle", never)
    from common.spec_implementation import dispatch
    dispatch.connect()
    return workflow


@pytest.fixture
def untouched(awake, monkeypatch):
    """The same, where the table and the workflow would fail the test too."""
    class Untouchable:
        def __getattr__(self, name):
            raise AssertionError(f"nothing is read or made for it: {name}")
    monkeypatch.setattr(implementation, "_worker", Untouchable())


def call(payload, session=SESSION):
    """Call the agent as AgentCore does. Return (status, body)."""
    answer = asyncio.run(main.invoke(payload, SimpleNamespace(session_id=session)))
    return (200, answer) if isinstance(answer, dict) else (answer.status_code, json.loads(answer.body))


def test_a_wake_up_takes_what_is_due_a_step_further_and_answers_with_counts(awake, envelope, requester):
    assert awake.handle(ISSUE_REQUEST, requester).code == "queued"
    status, answer = call(envelope)
    assert status == 200 and set(answer) == {"kind", "counts", "requestId"} and answer["kind"] == "wakeup"
    assert answer["counts"] == {"due": 1, "advanced": 1, "deferred": 0, "waiting": 0, "blocked": 0, "skipped": 0,
                                "failed": 0}
    assert len(awake.runner.launched) == 1
    assert SLUG not in json.dumps(answer)
    # The same call again is a second look, at nothing.
    assert call(envelope)[1]["counts"]["due"] == 0 and len(awake.runner.launched) == 1
    assert main.app.get_current_ping_status().value == "Healthy"  # what it said of being at work is taken back


def test_a_wake_up_is_refused_before_anything_is_looked_at(untouched, envelope, clock, monkeypatch):
    held = envelope[wakeup.FIELD]
    for payload in ({wakeup.FIELD: None}, {wakeup.FIELD: {}}, {wakeup.FIELD: dict(held, signature="0" * 64)},
                    {wakeup.FIELD: dict(held, purpose="slack")}, wakeup.envelope(b"x" * 40, SESSION, clock())):
        status, answer = call(payload)
        assert status == 403 and set(answer) == {"kind", "requestId"} and answer["kind"] == "wakeup_refused"
    assert call(envelope, session="spec-implementation-tick-another-session-00")[0] == 403
    clock.advance(wakeup.SECONDS + 1)
    assert call(envelope)[0] == 403


def test_where_the_workflow_is_off_a_wake_up_does_nothing(untouched, envelope, monkeypatch):
    monkeypatch.delenv(si.ENV_ENABLED)
    assert call(envelope)[0] == 403


def test_where_there_is_no_secret_nothing_passes(untouched, envelope, monkeypatch):
    monkeypatch.setattr(wakeup, "secret", lambda: None)
    assert call(envelope)[0] == 403


@pytest.mark.parametrize("more", [
    {"prompt": ISSUE_REQUEST}, {"prompt": OVERRIDE}, {"prompt": RESUME}, {"target": f"{SLUG}:specs/a"},
    {"result": {"status": "validated_complete"}}, {"actorId": "x"},
])
def test_work_a_result_or_a_consent_cannot_come_with_a_wake_up(untouched, envelope, more):
    assert call({**envelope, **more})[0] == 403


def test_a_message_that_only_talks_of_a_wake_up_is_a_message(awake, envelope, monkeypatch):
    said = []
    monkeypatch.setattr(implementation, "route", lambda payload, session: said.append(payload) or ("missing_issue", "x"))
    status, answer = call({"prompt": json.dumps(envelope)})
    assert status == 200 and answer["kind"] == "answer" and len(said) == 1
    assert awake.runner.launched == []


def test_a_tick_that_fails_says_nothing_of_why(awake, envelope, monkeypatch):
    def broken(limit, cursor=None):
        raise RuntimeError("SECRET")
    monkeypatch.setattr(awake.store, "due", broken)
    status, answer = call(envelope)
    assert status == 500 and "SECRET" not in json.dumps(answer) and answer["kind"] == "error"
    assert main.app.get_current_ping_status().value == "Healthy"


def test_the_workflow_a_wake_up_uses_is_the_one_that_may_write(monkeypatch):
    """And it is made once, with what makes attempts and the paths this deployment protects."""
    for name, value in {"SPEC_IMPLEMENTATION_TABLE": "runs", "GITHUB_ORG": "ExampleOrg",
                        "GITHUB_REPOSITORIES": SLUG, "GITHUB_APP_CLIENT_ID": "Iv23li", "GITHUB_APP_KEY_SECRET_ARN": "arn:k",
                        implementation.ENV_PROTECTED: "infra/, .github/CODEOWNERS,"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(implementation, "_worker", None)
    made = implementation.worker(main._executor)
    assert isinstance(made.app, transport.ImplementationApp) and made.executor.workflow is made
    assert made.protected == ("infra/", ".github/CODEOWNERS") and made.notify is implementation.notify
    assert made.executor.free() and implementation.worker(main._executor) is made


def test_a_notice_goes_where_the_request_was_made(monkeypatch):
    from common.slack import implementation_notices
    sent = []
    monkeypatch.setattr(implementation_notices, "post", lambda *said: sent.append(said) or Outcome(DELIVERED))
    detail = {"command": "/speckit-implement", "spec": "a", "branch": "feature/a"}
    where = {"kind": "slack", "channel": "C1", "thread": "111.222"}
    assert implementation.notify(where, "started", detail).state == DELIVERED
    assert sent[0][:2] == ("C1", "111.222") and "feature/a" in sent[0][2]
    assert implementation.notify({"kind": "console"}, "started", detail).state == UNDELIVERED and len(sent) == 1
