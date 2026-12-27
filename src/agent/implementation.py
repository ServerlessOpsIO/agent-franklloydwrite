"""The spec implementation workflow (`sdd-implement`) as this agent has it: how it is wired, and its wake-up.

A person's request does not come here. The model reads it, as it reads every
message, and hands the issue over with the tools in `implementing`.

In a conversation the workflow only reads GitHub, with a token that can only
read, and writes the run's record. Everything that changes a repository is
done later, on a wake-up.

A wake-up (`wake`) is the schedule's call: "look at what is due". It is told
apart from a message before anything else looks at it, is proven with a
secret of its own, and carries nothing to work on. What is due is found in the
table and taken a step further, here in the agent, which is also where an
attempt runs (`direct_execution`). It says only how many runs it looked at and
what became of them.
"""

import os
import time

import common.spec_implementation as si
from common.spec_implementation import dispatch, logs, wakeup

ENV_PROTECTED = "SPEC_IMPLEMENTATION_PROTECTED_PATHS"  # paths no commit may touch, comma-separated

_workflow = None
_worker = None


def build(store, app, clock=time.time):
    """Return the workflow as a conversation uses it.

    A conversation starts no work and sends no notice, so it is given neither
    the means to run a repository's command nor the means to tell anyone.
    """
    from common.spec_implementation.start import Workflow
    return Workflow(store=store, app=app, executor=None, notify=None, clock=clock)


def workflow():
    """Return this deployment's workflow as a conversation uses it, made once."""
    global _workflow
    if _workflow is None:
        from common.spec_implementation import github as transport
        from common.spec_implementation import state
        _workflow = build(
            state.Store(state.DynamoTable(os.environ["SPEC_IMPLEMENTATION_TABLE"]), time.time),
            transport.ReadingApp())
    return _workflow


# --- the schedule's wake-up -----------------------------------------------------


def notify(reply_context, code, detail):
    """Send a requester one message outside a reply, where they asked. Return what is known of it."""
    import common.slack.implementation_notices as implementation_notices
    from common.spec_implementation import wording
    from common.spec_implementation.notices import UNDELIVERED, Outcome
    if reply_context.get("kind") != "slack":
        return Outcome(UNDELIVERED, "no_place")
    return implementation_notices.post(
        reply_context.get("channel"), reply_context.get("thread"), wording.notice(code, detail))


def worker(executor):
    """Return this deployment's workflow as a wake-up uses it, made once: it may write, and make attempts.

    executor() returns what makes them. No other part of the agent is given this.
    """
    global _worker
    if _worker is None:
        from common.spec_implementation import github as transport
        from common.spec_implementation import state
        from common.spec_implementation.start import Workflow
        dispatch.connect()
        made = Workflow(
            store=state.Store(state.DynamoTable(os.environ["SPEC_IMPLEMENTATION_TABLE"]), time.time),
            app=transport.ImplementationApp(),
            executor=executor(), notify=notify, clock=time.time)
        made.executor.workflow = made
        made.protected = tuple(part.strip() for part in os.environ.get(ENV_PROTECTED, "").split(",") if part.strip())
        _worker = made
    return _worker


def wake(payload, session_id, executor, now=None):
    """Look at what is due, for a genuine wake-up. Return counts by outcome, or raise wakeup.Refused.

    Nothing is read or made for one that is refused: not the table, and not the workflow.
    """
    if not si.enabled():
        raise wakeup.Refused("disabled")
    wakeup.verify(payload, session_id, wakeup.secret(), time.time() if now is None else now)
    counts = dispatch.tick(worker(executor))
    logs.outcome("tick", **counts)
    return counts
