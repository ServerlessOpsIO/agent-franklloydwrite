"""The scheduled wake-up: what it proves, what it can carry, and that nothing else passes for one."""

import json

import pytest

from common.spec_implementation import identity, wakeup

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
