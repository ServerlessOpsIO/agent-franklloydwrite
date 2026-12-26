"""Who is asking, as the workflow may rely on it.

The agent is called with a payload any caller with the right to call it could
write. A name in that payload, a Slack user ID in it, an actor ID in it and a
display name are all only what the caller said. None of them decides who may
start or confirm an implementation.

What does is an assertion made by the ingress that verified the sender: the
Slack worker, which answers only messages Slack signed, from full members of
the connected workspace. It names a principal (`slack:<workspace>:<user>`),
where a reply goes, and the conversation it is for, and signs them with a
secret only the ingress and the agent hold. The agent checks the signature,
that it is fresh and that it is for this conversation, that it is a person in
Slack, and that the reply goes to a conversation of that person's own
workspace.

That is all it takes to ask. There is no list of people: a verified member may
ask, and what the workflow may then do is for GitHub and its other checks to
say. It is also all that is proven. Who someone is in Slack says nothing of
who they are on GitHub, so a request brings no GitHub user ID.

Nothing here changes any other route: with no secret set, nothing is signed
and nothing is sent.
"""

import hashlib
import hmac
import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

ENV_SECRET = "SPEC_IMPLEMENTATION_INGRESS_SECRET_ARN"

FIELD = "ingress"
ASSERTION_SECONDS = 5 * 60
SECRET_KEPT_SECONDS = 5 * 60
MIN_SECRET_BYTES = 32

SLACK = "slack"
_SLACK_PRINCIPAL = re.compile(r"slack:([A-Za-z0-9]+):([A-Za-z0-9]+)")


class Unverified(Exception):
    """The caller is not someone this workflow may act for. The reason is one fixed word."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Requester:
    """A verified caller: their principal, and where a reply reaches them.

    said is the message as they wrote it, when the ingress signed that too. A
    request or a confirmation is read from it and from nothing else: the
    prompt the model is given also holds what other people wrote before.

    github_user_id is who they are on GitHub, where that was verified. For a
    request from Slack it is not, and is None.
    """

    principal: str
    reply_context: Dict[str, Any] = field(default_factory=dict)
    said: Optional[str] = None
    github_user_id: Optional[int] = None


def slack_principal(team_id, user_id):
    return f"{SLACK}:{team_id}:{user_id}"


def slack_reply(team_id, channel, thread):
    return {"kind": SLACK, "team": team_id, "channel": channel, "thread": thread}


def _signed(principal, reply, session_id, issued_at, said=None):
    fields = {"principal": principal, "reply": reply, "session": session_id, "issuedAt": issued_at}
    if said is not None:
        fields["said"] = hashlib.sha256(said.encode("utf-8")).hexdigest()
    return json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign(secret, principal, reply, session_id, now=None, said=None):
    """Return the assertion the ingress sends with a request it verified.

    said is the sender's own message. When it is given it is signed with the
    rest, so that what the workflow acts on is what that person wrote.
    """
    issued_at = int(time.time() if now is None else now)
    signature = hmac.new(secret, _signed(principal, reply, session_id, issued_at, said), hashlib.sha256).hexdigest()
    assertion = {"principal": principal, "reply": reply, "issuedAt": issued_at, "signature": signature}
    if said is not None:
        assertion["said"] = said
    return assertion


def _in_slack(principal, reply):
    """Check that it is a person in Slack, answered in a conversation of their own workspace. Raises Unverified."""
    person = _SLACK_PRINCIPAL.fullmatch(principal)
    if person is None or reply.get("kind") != SLACK:
        raise Unverified("not_slack")
    if reply.get("team") != person.group(1):
        raise Unverified("wrong_workspace")
    channel, thread = reply.get("channel"), reply.get("thread")
    if not (isinstance(channel, str) and channel and (thread is None or isinstance(thread, str))):
        raise Unverified("no_place")


def verify(payload, session_id, secret, now):
    """Return the Requester a payload's assertion proves, or raise Unverified.

    Only the assertion is read. Whatever else the payload says about who is
    speaking is not looked at.
    """
    if not secret:
        raise Unverified("not_set_up")
    held = payload.get(FIELD) if isinstance(payload, dict) else None
    if not isinstance(held, dict):
        raise Unverified("unsigned")
    principal, reply = held.get("principal"), held.get("reply")
    issued_at, signature, said = held.get("issuedAt"), held.get("signature"), held.get("said")
    if not (isinstance(principal, str) and principal and isinstance(reply, dict)
            and type(issued_at) is int and isinstance(signature, str)
            and (said is None or isinstance(said, str))):
        raise Unverified("unsigned")
    expected = hmac.new(secret, _signed(principal, reply, session_id, issued_at, said), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise Unverified("bad_signature")
    if not -60 <= now - issued_at <= ASSERTION_SECONDS:
        raise Unverified("expired")
    _in_slack(principal, reply)
    return Requester(principal=principal, reply_context=reply, said=said)


# --- the shared secret --------------------------------------------------------

_kept: Dict[str, tuple] = {}  # which secret -> (bytes, when it was read)


def set_up(name=ENV_SECRET):
    return bool(os.environ.get(name))


def secret(client=None, clock=time.time, name=ENV_SECRET):
    """Return the ingress secret, read at most once in five minutes, or None when there is none.

    A secret too short to be one is treated as none. `name` is the setting
    that says which secret: the wake-up has one of its own (`wakeup`).
    """
    if not set_up(name):
        return None
    now = clock()
    if name in _kept and now - _kept[name][1] < SECRET_KEPT_SECONDS:
        return _kept[name][0]
    held = None
    try:
        if client is None:
            import boto3
            client = boto3.client("secretsmanager")
        held = client.get_secret_value(SecretId=os.environ[name])["SecretString"]
    except Exception:
        pass  # Its text may name the secret; none of it is kept.
    value = (held or "").strip().encode("utf-8")
    if len(value) < MIN_SECRET_BYTES:
        return None
    _kept[name] = (value, now)
    return value


def reset():
    _kept.clear()
