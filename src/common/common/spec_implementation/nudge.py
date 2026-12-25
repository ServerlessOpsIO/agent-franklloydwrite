"""Saying that a run was queued, so that it is begun now and not when the schedule next fires.

A conversation may not do the work, and does not wake the agent itself. It
puts one event on the account's event bus. A rule passes that to the function
behind the schedule, which wakes the agent as it does on any tick, in a
runtime session of its own.

The event says that there is something to look at, and nothing else: not
which run, who asked or where. What is due is found in the table, as always.
So an event too many is only another look, and one that is lost costs no more
than the wait for the schedule. Sending it never fails the request it follows.
"""

import os

from common.spec_implementation import logs

ENV_SOURCE = "SPEC_IMPLEMENTATION_EVENT_SOURCE"  # names this deployment's own events; the bus is shared
DETAIL_TYPE = "Spec run queued"
SECONDS = 3

_client = None


def _events():
    global _client
    if _client is None:
        import boto3
        from botocore.config import Config
        _client = boto3.client("events", config=Config(
            connect_timeout=SECONDS, read_timeout=SECONDS, retries={"total_max_attempts": 2}))
    return _client


def send(client=None):
    """Say that a run was queued. Return whether the event was taken."""
    source, error = os.environ.get(ENV_SOURCE), None
    if not source:
        return False
    try:
        answer = (client or _events()).put_events(
            Entries=[{"Source": source, "DetailType": DETAIL_TYPE, "Detail": "{}"}])
        taken = answer.get("FailedEntryCount") == 0
    except Exception as failed:  # pylint: disable=broad-except
        taken, error = False, type(failed).__name__
    logs.outcome("nudged", outcome="sent" if taken else "not_sent", error=error)
    return taken


def is_one(event):
    """Say whether an event is this deployment's own word that a run was queued."""
    source = os.environ.get(ENV_SOURCE)
    return bool(source and event.get("source") == source and event.get("detail-type") == DETAIL_TYPE)
