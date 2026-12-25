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


@pytest.mark.parametrize("principal", ["slack:T1:U1", "slack:T1:U9", "slack:T1:W2ABC"])
def test_any_member_slack_verified_may_ask_and_nothing_is_said_of_who_they_are_on_github(principal, monkeypatch):
    # What an earlier deployment was given to say who may ask is not read, whatever it says.
    monkeypatch.setenv("SPEC_IMPLEMENTATION_PRINCIPALS", '{"slack:T1:U1": 101}')
    who = identity.verify(signed(principal), SESSION, SECRET, NOW + 10)
    assert who == identity.Requester(principal, REPLY)
    assert who.github_user_id is None


def test_a_direct_message_has_no_thread_and_is_as_good():
    reply = identity.slack_reply("T1", "D1", None)
    assert identity.verify(signed(reply=reply), SESSION, SECRET, NOW).reply_context == reply


@pytest.mark.parametrize("principal, reply", [
    ("service:ci", {"kind": "service"}),
    ("service:ci", REPLY),                                  # a service that says it is answered in Slack
    ("slack:T1:U1", {"kind": "service"}),
    ("slack:T1:U1", {**REPLY, "kind": "console"}),
    ("slack:T1", REPLY), ("slack::U1", REPLY), ("slack:T1:", REPLY), ("slack:T1:U1:U2", REPLY), ("ana", REPLY),
])
def test_only_a_person_in_slack_answered_in_slack_may_ask(principal, reply):
    """A genuine signature is not enough: another caller that can sign is not a way in."""
    assert reason(signed(principal, reply)) == "not_slack"


@pytest.mark.parametrize("reply", [
    identity.slack_reply("T2", "C1", "111.222"), identity.slack_reply(None, "C1", "111.222"),
    identity.slack_reply("", "C1", "111.222"), {"kind": "slack", "channel": "C1", "thread": "111.222"},
])
def test_the_place_for_the_answer_is_in_the_senders_own_workspace(reply):
    assert reason(signed(reply=reply)) == "wrong_workspace"


@pytest.mark.parametrize("reply", [
    identity.slack_reply("T1", None, "111.222"), identity.slack_reply("T1", "", None),
    identity.slack_reply("T1", ["C1"], None), identity.slack_reply("T1", "C1", 111.222),
])
def test_a_place_that_is_none_is_not_accepted(reply):
    assert reason(signed(reply=reply)) == "no_place"


def test_what_the_payload_says_about_the_speaker_counts_for_nothing():
    # Every field a caller could write.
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
