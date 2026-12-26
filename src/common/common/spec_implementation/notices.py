"""Telling the requester that their work has started, is ready for review or no longer is, and what became of it.

Sending a message is one attempt with three possible ends, and the difference
between the last two is what decides whether it may be sent again:

- `delivered`: the other side said it has the message;
- `confirmed_undelivered`: it is certain that it does not. It refused the
  message, or was never reached. Another attempt cannot say it twice;
- `uncertain`: anything else. An answer that did not come is not a refusal.
  Another attempt could say it twice, so there is none.

Most messages are sent once and that is the end of it. Three are not:
`started`, once the issue has the start of the work; `ready`,
once the issue says the pull request is ready for review; and `withdrawn`,
once a correction was pushed after that. Each is a change in what is true of
the work, and is kept on the run, in `run.notices`, from the write
that records the change until it is settled:

    pending -> sending -> delivered
                       -> uncertain
                       -> confirmed_undelivered -> sending ... -> exhausted
    pending, confirmed_undelivered -> superseded

- `sending` is saved before the message is sent. A worker that dies there
  leaves it behind, and nobody can tell whether the message went out: it is
  `uncertain` from then on, and is not sent again.
- Only a message that certainly did not arrive is tried again: twice, after a
  wait, and no sooner than the other side asked for.
- A `ready` that no longer holds is `superseded` and never sent. A withdrawal
  goes first: no `ready` is sent while one is still to be settled, so none
  can arrive after it.
- A `started` is given up as soon as there is newer news to keep, or the work
  stops. There is one for each generation of a run, and none is made up later
  for a run that started before there were any.

What is kept is IDs, states and times, and where the requester asked. It is
their own conversation, whoever asked for the correction, and wherever they
confirmed something since. Whether a `ready`
still holds is not known here: `watch` asks GitHub before each attempt.
Nothing here writes to GitHub or starts an attempt.
"""

from dataclasses import dataclass
from typing import Any, Dict, Optional

from common.spec_implementation import BLOCKED, PAUSED, logs

STARTED = "started"
READY = "ready"
WITHDRAWN = "withdrawn"

PENDING = "pending"
SENDING = "sending"

DELIVERED = "delivered"
UNDELIVERED = "confirmed_undelivered"
UNCERTAIN = "uncertain"
EXHAUSTED = "exhausted"
SUPERSEDED = "superseded"
UNSENT = (PENDING, UNDELIVERED)  # may still be sent

WAITS = (60, 10 * 60)            # seconds before the second and the third attempt
MOST_ATTEMPTS = 1 + len(WAITS)
KEPT = 20                        # notices kept on a run; the oldest settled ones go first


@dataclass(frozen=True)
class Outcome:
    """How one attempt to send a message ended. The reason is one fixed word."""

    state: str
    reason: Optional[str] = None
    receipt: Optional[Dict[str, Any]] = None  # where the message is, when it was delivered
    retry_after: Optional[int] = None         # seconds the other side asked to be left alone for


# --- what is kept -----------------------------------------------------------------


def record(run, kind, step, head, now, **detail):
    """Keep that something is to be told, once for each step on the issue. Return the notice.

    step is the milestone on the issue that says the same. A newer notice
    takes the place of a `started` and of every `ready` that was not sent, and
    a newer withdrawal that of an older one. Saving the run is the caller's,
    together with what the notice is about. A start has no pull request yet,
    and no commit.
    """
    name = f"{kind}:{run.generation}:{step}"
    for held in run.notices:
        if held["id"] == name:
            return held
    supersede(run, STARTED, READY, kind)
    notice = {"id": name, "kind": kind, "run_id": run.run_id, "generation": run.generation, "step": step,
              "head": head, "pull": (run.pr or {}).get("number"), "url": (run.pr or {}).get("url"),
              "to": dict(run.reply_context), "requester": run.requester_principal,
              "detail": detail, "state": PENDING, "attempts": 0, "due_at": now, "reason": None, "receipt": None}
    run.notices.append(notice)
    settled = [held for held in run.notices if held["state"] not in UNSENT + (SENDING,)]
    for held in settled[:max(len(run.notices) - KEPT, 0)]:
        run.notices.remove(held)
    return notice


def supersede(run, *kinds):
    """Give up the notices of these kinds that were not sent: what they say no longer holds."""
    for held in run.notices:
        if held["kind"] in kinds and held["state"] in UNSENT:
            held.update(state=SUPERSEDED, due_at=None)


def abandoned(run):
    """Settle what a worker that is gone was sending. Only for the worker that holds the run now."""
    for held in run.notices:
        if held["state"] == SENDING:
            held.update(state=UNCERTAIN, reason="interrupted", due_at=None)
            _log(run, held)


def unsent(run, kind):
    """Return the one notice of a kind that may still be sent, or None."""
    return next((held for held in run.notices if held["kind"] == kind and held["state"] in UNSENT), None)


def due(run, kind, now):
    """Return the notice of a kind that is to be sent now, or None. A withdrawal goes before any `ready`."""
    held = unsent(run, kind)
    if held is None or held["due_at"] > now or (kind == READY and unsent(run, WITHDRAWN)):
        return None
    return held


def outstanding(run):
    """Return when a run that is not looked at by itself is due for its withdrawal alone, or None.

    One that is waiting to be told to go on, or was stopped, still owes the
    requester that. It owes no `ready`: whether that holds is found only by
    following the pull request.
    """
    if run.state not in (PAUSED, BLOCKED):
        return None
    return next((held["due_at"] for held in run.notices
                 if held["kind"] == WITHDRAWN and held["state"] in UNSENT + (SENDING,)), None)


def next_at(run, now):
    """Return when the next attempt after now is to be made, or None."""
    return min((held["due_at"] for held in run.notices if held["state"] in UNSENT and held["due_at"] > now),
               default=None)


# --- one attempt --------------------------------------------------------------------


def _log(run, notice):
    logs.outcome("notice", run, kind=notice["kind"], outcome=notice["state"], reason=notice["reason"],
                 attempts=notice["attempts"], head=notice["head"], pull=notice["pull"])


def send(workflow, run, notice):
    """Make one attempt at a notice, for a held run. That it is being made is saved first.

    Raises Conflict when someone else changed the run: before the attempt,
    nothing was sent; after it, what became of it is not known, and the next
    look settles it as that.
    """
    notice.update(state=SENDING, attempts=notice["attempts"] + 1, due_at=workflow.clock(), reason=None)
    workflow.store.save(run)
    came_to = workflow.send(run, notice["kind"], notice["to"], pull=notice["url"], **notice["detail"])
    notice.update(state=came_to.state, reason=came_to.reason, receipt=came_to.receipt, due_at=None)
    if came_to.state == UNDELIVERED:
        if notice["attempts"] < MOST_ATTEMPTS:
            wait = max(WAITS[notice["attempts"] - 1], came_to.retry_after or 0)
            notice["due_at"] = workflow.clock() + wait
        else:
            notice["state"] = EXHAUSTED
    workflow.store.save(run)
    _log(run, notice)


def tell(workflow, run, kind):
    """Make an attempt at the notice of a kind, for a held run, if one is due. What becomes of it stops nothing."""
    notice = due(run, kind, workflow.clock())
    if notice is not None:
        send(workflow, run, notice)
