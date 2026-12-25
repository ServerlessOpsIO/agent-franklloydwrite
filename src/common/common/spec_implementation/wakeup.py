"""The scheduled wake-up: "look at what is due", and nothing more.

The schedule cannot do any of the work. It calls the agent, and the agent
finds in its own table which runs are due. The call is told apart from a
message by one field, `wakeup`, and it is proven the way the ingress proves a
person (`identity`), with these differences:

- it has a secret of its own, which only the scheduled function and the agent
  can read. The ingress cannot make a wake-up, and the scheduled function
  cannot speak for a person;
- it is signed for one purpose and for the one runtime session it is sent to,
  and is good for two minutes;
- it names no target and has no place for one. A payload that holds a wake-up
  and anything else is refused as a whole, and so is a wake-up with anything
  extra in it. A request, a result and a consent cannot come this way.

A wake-up that is sent twice is only a second look. What is due is decided by
the table, and who may work on it by the claim on the run.
"""

import hashlib
import hmac
import json
import time
import uuid

from common.spec_implementation import identity

ENV_SECRET = "SPEC_IMPLEMENTATION_WAKEUP_SECRET_ARN"

FIELD = "wakeup"
VERSION = 1
PURPOSE = "spec-implementation-due-work"
SECONDS = 2 * 60
EARLY_SECONDS = 60  # how far the two clocks may be apart
PARTS = frozenset(("version", "purpose", "issuedAt", "nonce", "signature"))


class Refused(Exception):
    """A payload is not this deployment's wake-up. The reason is one fixed word."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _signature(secret, session_id, issued_at, nonce):
    signed = json.dumps({"version": VERSION, "purpose": PURPOSE, "session": session_id, "issuedAt": issued_at,
                         "nonce": nonce}, sort_keys=True, separators=(",", ":"))
    return hmac.new(secret, signed.encode("utf-8"), hashlib.sha256).hexdigest()


def envelope(secret, session_id, now=None):
    """Return the whole payload that wakes the agent in one runtime session."""
    issued_at, nonce = int(time.time() if now is None else now), uuid.uuid4().hex
    return {FIELD: {"version": VERSION, "purpose": PURPOSE, "issuedAt": issued_at, "nonce": nonce,
                    "signature": _signature(secret, session_id, issued_at, nonce)}}


def present(payload):
    """Say whether a payload is meant as a wake-up. One that is, is never handled as a message."""
    return isinstance(payload, dict) and FIELD in payload


def verify(payload, session_id, secret, now):
    """Return when a payload is a wake-up for this session, made just now. Raises Refused otherwise."""
    if not secret:
        raise Refused("not_set_up")
    held = payload.get(FIELD) if isinstance(payload, dict) and set(payload) == {FIELD} else None
    if not isinstance(held, dict) or set(held) != PARTS or type(held["version"]) is not int \
            or type(held["issuedAt"]) is not int or not all(
                isinstance(held[name], str) and held[name] for name in ("purpose", "nonce", "signature")):
        raise Refused("malformed")
    if held["version"] != VERSION or held["purpose"] != PURPOSE:
        raise Refused("wrong_purpose")
    expected = _signature(secret, session_id, held["issuedAt"], held["nonce"])
    if not hmac.compare_digest(expected.encode("ascii"), held["signature"].encode("utf-8")):
        raise Refused("bad_signature")
    if not -EARLY_SECONDS <= now - held["issuedAt"] <= SECONDS:
        raise Refused("expired")


def secret(client=None, clock=time.time):
    """Return the wake-up's own secret, or None when this deployment has none."""
    return identity.secret(client, clock, name=ENV_SECRET)
