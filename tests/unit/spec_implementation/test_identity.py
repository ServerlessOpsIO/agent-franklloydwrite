"""Who is asking: only what the verified ingress signed counts."""

import json

import pytest

from common.spec_implementation import identity

SECRET = b"an-ingress-secret-of-thirty-two-bytes-or-more"
SESSION = "slack-T1-C1-1731790000-111111-and-some-more"
KNOWN = {"slack:T1:U1": 101, "service:ci": 202}
REPLY = identity.slack_reply("T1", "C1", "111.222")
NOW = 1_800_000_000


def signed(principal="slack:T1:U1", reply=REPLY, session=SESSION, secret=SECRET, now=NOW, **payload):
    return {**payload, identity.FIELD: identity.sign(secret, principal, reply, session, now)}


def reason(payload, session=SESSION, secret=SECRET, known=KNOWN, now=NOW):
    with pytest.raises(identity.Unverified) as refused:
        identity.verify(payload, session, secret, known, now)
    return refused.value.reason


def test_a_signed_sender_is_bound_to_their_github_user_id():
    who = identity.verify(signed(), SESSION, SECRET, KNOWN, NOW + 10)
    assert who == identity.Requester("slack:T1:U1", 101, REPLY)


def test_a_service_can_be_a_principal_too():
    assert identity.verify(signed("service:ci", {"kind": "service"}), SESSION, SECRET, KNOWN, NOW).github_user_id == 202


def test_what_the_payload_says_about_the_speaker_counts_for_nothing():
    # Every field a caller could write, naming someone who is in the list.
    payload = {"prompt": "sdd-implement x/y:specs/z", "slackUserId": "U1", "actorId": "slack:T1:U1",
               "speakerName": "ana", "githubUserId": 101, "principal": "slack:T1:U1"}
    assert reason(payload) == "unsigned"
    assert reason({**payload, identity.FIELD: {"principal": "slack:T1:U1", "reply": REPLY}}) == "unsigned"
    assert reason({**payload, identity.FIELD: {"principal": "slack:T1:U1", "reply": REPLY, "issuedAt": NOW,
                                               "signature": "0" * 64}}) == "bad_signature"
    assert reason("sdd-implement") == "unsigned"


def test_a_signature_is_for_one_sender_one_reply_and_one_conversation():
    payload = signed()
    for change in ({"principal": "service:ci"}, {"reply": {**REPLY, "channel": "C2"}}, {"issuedAt": NOW + 1}):
        tampered = {identity.FIELD: {**payload[identity.FIELD], **change}}
        assert reason(tampered) == "bad_signature"
    assert reason(payload, session="another-conversation") == "bad_signature"
    assert reason(signed(secret=b"x" * 40)) == "bad_signature"


def test_an_old_assertion_is_not_accepted():
    assert reason(signed(), now=NOW + identity.ASSERTION_SECONDS + 1) == "expired"
    assert reason(signed(now=NOW + 3600)) == "expired"  # nor one from the future


def test_a_sender_the_deployment_has_not_listed_is_not_approved():
    assert reason(signed("slack:T1:U9")) == "unmapped"
    assert reason(signed("slack:T2:U1")) == "unmapped"  # the same user ID in another workspace


def test_with_no_secret_nobody_is_verified():
    assert reason(signed(), secret=None) == "not_set_up"


def test_the_list_takes_only_whole_positive_numbers():
    text = json.dumps({"slack:T1:U1": 101, "slack:T1:U2": "102", "slack:T1:U3": True, "slack:T1:U4": 0,
                       "slack:T1:U5": 1.5})
    assert identity.principals(text) == {"slack:T1:U1": 101}
    assert identity.principals("") == {} and identity.principals("[1]") == {} and identity.principals("{") == {}


class Secrets:
    def __init__(self, value):
        self.value, self.reads = value, 0

    def get_secret_value(self, SecretId):
        self.reads += 1
        if self.value is None:
            raise RuntimeError("arn:the-secret's-name must not travel")
        return {"SecretString": self.value}


@pytest.fixture(autouse=True)
def no_kept_secret():
    identity.reset()
    yield
    identity.reset()


def test_the_secret_is_read_rarely_and_a_short_one_is_none(monkeypatch):
    assert identity.secret(Secrets("x" * 40)) is None  # not set up: nothing is read
    monkeypatch.setenv(identity.ENV_SECRET, "arn:secret")
    held = Secrets(" " + "x" * 40 + "\n")
    times = iter([0, 10, 400])
    assert identity.secret(held, clock=lambda: next(times)) == b"x" * 40
    assert identity.secret(held, clock=lambda: next(times)) == b"x" * 40
    assert held.reads == 1
    identity.secret(held, clock=lambda: next(times))
    assert held.reads == 2
    identity.reset()
    assert identity.secret(Secrets("short")) is None
    assert identity.secret(Secrets(None)) is None
