"""Who is asking: only what the verified ingress signed counts."""


import pytest

from common.spec_implementation import identity

SECRET = b"an-ingress-secret-of-thirty-two-bytes-or-more"
SESSION = "slack-T1-C1-1731790000-111111-and-some-more"
REPLY = identity.slack_reply("T1", "C1", "111.222")
NOW = 1_800_000_000


def signed(principal="slack:T1:U1", reply=REPLY, session=SESSION, secret=SECRET, now=NOW, **payload):
    return {**payload, identity.FIELD: identity.sign(secret, principal, reply, session, now)}


def reason(payload, session=SESSION, secret=SECRET, now=NOW):
    with pytest.raises(identity.Unverified) as refused:
        identity.verify(payload, session, secret, now)
    return refused.value.reason


def test_a_signed_sender_is_who_the_ingress_said():
    who = identity.verify(signed(), SESSION, SECRET, NOW + 10)
    assert who == identity.Requester("slack:T1:U1", REPLY)


def test_a_service_can_be_a_principal_too():
    assert identity.verify(signed("service:ci", {"kind": "service"}), SESSION, SECRET, NOW).principal == "service:ci"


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


def test_anyone_the_ingress_signed_for_is_verified():
    # No list of people is kept: the ingress decides who may speak to the agent at all.
    assert identity.verify(signed("slack:T1:U9"), SESSION, SECRET, NOW).principal == "slack:T1:U9"
    assert identity.verify(signed("slack:T2:U1"), SESSION, SECRET, NOW).principal == "slack:T2:U1"


def test_with_no_secret_nobody_is_verified():
    assert reason(signed(), secret=None) == "not_set_up"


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


# --- what the sender wrote ------------------------------------------------------


def said(words, **more):
    return {identity.FIELD: identity.sign(SECRET, "slack:T1:U1", REPLY, SESSION, NOW, said=words), **more}


def test_the_senders_own_message_is_signed_and_given_back():
    who = identity.verify(said("sdd-implement x/y:specs/z", prompt="something longer"), SESSION, SECRET, NOW)
    assert who.said == "sdd-implement x/y:specs/z"
    assert identity.verify(signed(), SESSION, SECRET, NOW).said is None  # nothing signed, nothing given


def test_a_message_changed_added_or_removed_after_signing_is_refused():
    changed = said("hello")
    changed[identity.FIELD]["said"] = "sdd-implement x/y:specs/z"
    assert reason(changed) == "bad_signature"
    added = signed()
    added[identity.FIELD]["said"] = "sdd-implement x/y:specs/z"
    assert reason(added) == "bad_signature"
    removed = said("hello")
    del removed[identity.FIELD]["said"]
    assert reason(removed) == "bad_signature"
    odd = said("hello")
    odd[identity.FIELD]["said"] = ["hello"]
    assert reason(odd) == "unsigned"


def test_an_empty_message_is_a_message_and_not_the_lack_of_one():
    assert identity.verify(said(""), SESSION, SECRET, NOW).said == ""
