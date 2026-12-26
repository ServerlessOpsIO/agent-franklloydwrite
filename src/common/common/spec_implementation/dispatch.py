"""One look at the runs that are due.

A tick carries no target and no text, and none is read from it: what is due
is found in the table, and each run is taken a step further. A tick is never
a new request and never a consent.

It does a bounded amount each time: a few runs, for a few minutes. A run it
cannot advance because GitHub could not be read is looked at again later,
after a wait that grows, or after as long as GitHub asked. One that is denied
what it needs is stopped, and is not looked at again until someone asks. A
tick that comes twice, or beside another, finds the runs held and leaves them
alone.
"""

from typing import Any, Callable, Dict

import common.spec_implementation as si
from common.spec_implementation import logs, start
from common.spec_implementation.github import Denied, Unavailable, stopped
from common.spec_implementation.state import Conflict

TICK_RUNS = 10          # runs looked at in one tick
TICK_SECONDS = 200      # no further run is begun after this long
NO_HANDLER_SECONDS = 5 * 60

# What takes a run in each state a step further: state -> callable(workflow, run).
HANDLERS: Dict[str, Callable[[Any, Any], None]] = {}


def connect():
    """Connect each state to the part of the workflow that advances it."""
    if HANDLERS:
        return
    from common.spec_implementation import delivery, watch
    HANDLERS.update({
        si.QUEUED: start.begin,
        si.IMPLEMENTING: delivery.follow,
        si.WATCHING: watch.follow,
        si.READY: watch.follow,
        # Neither goes on by itself. They are due only for a notice the requester is still owed.
        si.PAUSED: watch.only_tell,
        si.BLOCKED: watch.only_tell,
    })


def advance(workflow, run):
    """Take one held run a step further. Return how it went, as one word."""
    handler = HANDLERS.get(run.state)
    if handler is None:
        workflow.store.defer(run, NO_HANDLER_SECONDS)
        return "deferred"
    try:
        handler(workflow, run)
        return "advanced"
    except Denied as denied:
        # Where it was needed names its own step (`required`). This is for what no step named.
        workflow.stop(run, stopped("repository", denied.reason))
        return "blocked"
    except Unavailable as unavailable:
        workflow.store.defer(run, unavailable.retry_after)
        return "deferred"
    except si.Blocked as blocked:
        workflow.stop(run, blocked)
        return "blocked"
    except start.NoRoom:
        return "waiting"  # still due, and first in line at the next tick
    except Conflict:
        return "skipped"  # someone else changed the run; they have it


def tick(workflow, limit=TICK_RUNS, seconds=TICK_SECONDS):
    """Advance the runs that are due, within this tick's bounds. Return counts by outcome."""
    store, clock = workflow.store, workflow.clock
    began = clock()
    cursor = store.cursor()
    runs, after = store.due(limit, cursor)
    if cursor is not None and not runs:
        runs, after = store.due(limit, None)  # the end was reached: begin again
    counts = {"due": len(runs), "advanced": 0, "deferred": 0, "waiting": 0, "blocked": 0, "skipped": 0,
              "failed": 0}
    for found in runs:
        if clock() - began > seconds:
            after = None  # what is left is still due, and comes first next time
            break
        run = store.again(found)
        if run is None or run.due_at is None or run.due_at > clock():
            counts["skipped"] += 1
            continue
        try:
            store.claim(run)
        except Conflict:
            counts["skipped"] += 1
            continue
        outcome = "failed"
        try:
            outcome = advance(workflow, run)
        except Exception as error:  # pylint: disable=broad-except
            # Its text may quote what GitHub or a repository said, so only its kind is kept.
            logs.outcome("run_failed", run, error=type(error).__name__)
            store.defer(run)
        finally:
            store.release(run)
        counts[outcome] += 1
        logs.outcome("run_looked_at", run, outcome=outcome)
    store.set_cursor(after)
    return counts
