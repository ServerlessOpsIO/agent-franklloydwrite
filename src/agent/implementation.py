"""The agent's way into the spec implementation workflow (`sdd-implement`).

A request for new work (`Please work on <a GitHub issue>`, or `sdd-implement`
in its place), and either of the two confirmations the workflow may ask for,
is answered here and never reaches the model. The model does not decide
whether a message is one of them, is not shown the answer being worked out,
and cannot be talked into starting or confirming anything.

What counts is narrow on purpose:

- The workflow must be turned on for this deployment. Otherwise nothing here
  does anything, and a message goes to the model as it always did.
- The caller must be verified: the payload carries an assertion, signed by the
  ingress, of who wrote the message, where to answer them, and what they
  wrote. A name or an ID elsewhere in the payload is not looked at. Whoever
  it is must be on the deployment's list, which gives their GitHub user ID.
- The message must begin as a request does, or be, whole and exactly, one of
  the two confirmations. The text that is read is the signed one, the sender's
  own, and nothing else: not the prompt, which also holds what others wrote
  before, and nothing Slack attached to the message. A verified sender whose
  words were not signed has asked for nothing.

A message that is for the workflow from a caller who cannot be verified, or
whose words were not signed, gets a fixed refusal. The prompt is read for that
alone: to tell whether a refusal is owed, and never to start or confirm
anything. Any other message is not this module's, and `route` returns None.

In a conversation the workflow only reads GitHub, with a token that can only
read, and writes the run's record. Everything that changes a repository is
done later, by the scheduled function.
"""

import os
import time

import common.spec_implementation as si
from common.spec_implementation import identity, resolve

NOT_VERIFIED_TEXT = ("I take on work only when I can verify who is asking, and here I cannot. "
                     "I have read and changed nothing.")
NO_WORDS_TEXT = ("I take on work only from a message whose own words reach me verified, and here they did not. "
                 "I have read and changed nothing.")
NOT_PERMITTED_TEXT = ("You are not on this deployment's list of people who may ask for an implementation. "
                      "I have read and changed nothing.")

ROUTE = si.COMMAND  # what a routed request is called in the request's log record

_workflow = None


def build(store, app, repositories, clock=time.time):
    """Return the workflow as a conversation uses it.

    A conversation starts no runner, stores no artifact and sends no notice,
    so it is given none of the three, and no secret to sign a job with.
    """
    from common.spec_implementation.start import Workflow
    return Workflow(store=store, app=app, artifacts=None, launch=None, notify=None, clock=clock,
                    repositories=repositories, secret=None)


def workflow():
    """Return this deployment's workflow as a conversation uses it, made once."""
    global _workflow
    if _workflow is None:
        from common.spec_implementation import github as transport
        from common.spec_implementation import state
        _workflow = build(
            state.Store(state.DynamoTable(os.environ["SPEC_IMPLEMENTATION_TABLE"]), time.time),
            transport.ReadingApp(os.environ.get("GITHUB_ORG") or ""), transport.approved())
    return _workflow


def addressed(text):
    """Say whether a message is written to the workflow: a request, well formed or not, or a confirmation."""
    return resolve.is_request(text) or resolve.confirmation(text) is not None


def route(payload, session_id, now=None):
    """Return (outcome code, reply text) for a message that is for the workflow, or None for any other."""
    if not si.enabled():
        return None
    prompt = payload.get("prompt") if isinstance(payload.get("prompt"), str) else ""
    try:
        requester = identity.verify(payload, session_id, identity.secret(), identity.principals(),
                                    time.time() if now is None else now)
    except identity.Unverified as unverified:
        # What the message says is read here only to tell whether a refusal is owed.
        held = payload.get(identity.FIELD)
        said = held.get("said") if isinstance(held, dict) and isinstance(held.get("said"), str) else prompt
        if not addressed(said):
            return None
        if unverified.reason == "unmapped":
            return "not_permitted", NOT_PERMITTED_TEXT
        return "not_verified", NOT_VERIFIED_TEXT
    if requester.said is None:
        # Who is asking is proven, and what they wrote is not. The prompt is not their words.
        return ("not_verified", NO_WORDS_TEXT) if addressed(prompt) else None
    said = requester.said
    if not addressed(said):
        return None
    outcome = workflow().handle(said, requester)
    return (outcome.code, outcome.text) if outcome is not None else None
