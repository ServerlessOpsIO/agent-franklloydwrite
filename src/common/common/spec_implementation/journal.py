"""Writing to GitHub once, and knowing that it happened.

A write to GitHub can be accepted and its answer lost. Sent again, it would
make a second commit, a second pull request or a second comment. So every
write the workflow makes goes through here:

1. Before the write, what is about to be done is recorded: an intent, named by
   the run, the action and the step it is for.
2. The write is made only by the worker that holds the run, checked at that
   moment, so a worker that ran past its lease writes nothing.
3. Its outcome is recorded: confirmed, with the ID of what was made.

When a step is asked for again and its intent is not confirmed, GitHub is
asked first whether the thing is there. If it is, that is the confirmation and
nothing is written. If it is not, the write is made. If GitHub cannot say, the
step stops (Unconfirmed) and nothing is written until it can. The same when
the app is denied the look: what was begun stays begun, and is settled in the
same place when there is access again.

A comment on the issue carries a marker, hidden in its text, that names the
run, the milestone and, where it matters, the commit. That is how a comment
already posted is found again without keeping its text.

Three things are told apart for whoever reports on a run: what is confirmed,
a milestone that could not be reported (ReportingFailed), and a write whose
outcome is not known (Unconfirmed).
"""

from common.spec_implementation import Blocked
from common.spec_implementation.github import Denied, Refused, Unavailable, Uncertain, stopped
from common.spec_implementation.state import Conflict

PREPARED = "prepared"
CONFIRMED = "confirmed"
NEEDS_RECONCILIATION = "needs_reconciliation"

MARK = "sdd-implement"

COMMENT = "comment"
START = "start"
PR_OPENED = "pr_opened"
READY = "ready_for_review"
READINESS_PENDING = "readiness_pending"
BLOCKER = "blocker"


class Unconfirmed(Blocked):
    """A write was sent, or begun, and it is not known whether GitHub has it."""

    def __init__(self, step, reason="unconfirmed", **detail):
        super().__init__(step, reason, **detail)


class ReportingFailed(Blocked):
    """A milestone could not be confirmed on the issue. The work it reports is not undone by that."""


def marker(run_id, kind, head=None):
    """Return the hidden mark of one milestone of one run."""
    parts = [MARK, run_id, kind] + ([head] if head else [])
    return f"<!-- {':'.join(parts)} -->"


def step_of(kind, head=None):
    return f"{kind}:{head}" if head else kind


class Journal:
    def __init__(self, store):
        self.store = store

    def confirmed(self, run, action, step):
        """Return the ID of what a step made, when it is confirmed, else None."""
        intent = self.store.intent(run, action, step)
        return intent.get("remote_id") if intent and intent["state"] == CONFIRMED else None

    def progress(self, run):
        """Return (confirmed steps, steps whose outcome is not known), each as (action, step)."""
        done, open_ = [], []
        for intent in self.store.intents(run):
            (done if intent["state"] == CONFIRMED else open_).append((intent["action"], intent["logical_step"]))
        return done, open_

    def perform(self, run, action, step, write, probe, expected_head=None, expected_pr=None,
                milestone_marker=None):
        """Make one write once. Return the ID of what it made.

        write() makes it and returns the ID. If it reads anything, it does so
        before it writes. probe() asks GitHub whether it is already there: the
        ID, or None when it certainly is not.
        """
        intent = self.store.intent(run, action, step)
        if intent and intent["state"] == CONFIRMED:
            return intent["remote_id"]
        if intent is None:
            intent = {"run_id": run.run_id, "action": action, "logical_step": step,
                      "expected_head": expected_head, "expected_pr": expected_pr,
                      "milestone_marker": milestone_marker, "remote_id": None, "state": PREPARED}
            begun = True
            try:
                self.store.put_intent(run, intent, new=True)
            except Conflict:
                begun = False
            if not begun:
                raise Blocked(step, "in_progress")
        else:
            # It was begun before and never confirmed. Look before writing again.
            found = self._look(run, intent, probe)
            if found is not None:
                return self._confirm(run, intent, found)

        if not self.store.holds(run):
            raise Blocked(step, "lease_lost")
        made, refused, denied = None, None, None
        try:
            made = write()
        except Refused as error:
            refused = error.reason
        except Denied as error:
            denied = error.reason
        except (Uncertain, Unavailable):
            pass
        if refused is not None:
            self.store.drop_intent(run, action, step)  # GitHub said no: it did not happen
            raise Blocked(step, "refused", why=refused)
        if denied is not None:
            self.store.drop_intent(run, action, step)  # it did not get as far as the write
            raise stopped(step, denied)
        if made is None:
            made = self._look(run, intent, probe)
            if made is None:
                self._unsettled(run, intent)
                raise Unconfirmed(step)
        return self._confirm(run, intent, made)

    def _look(self, run, intent, probe):
        try:
            return probe()
        except Denied:
            reason = "denied"
        except Unavailable:
            reason = "unreadable"
        self._unsettled(run, intent)
        raise Unconfirmed(intent["logical_step"], reason)

    def _unsettled(self, run, intent):
        if intent["state"] != NEEDS_RECONCILIATION:
            intent["state"] = NEEDS_RECONCILIATION
            self.store.put_intent(run, intent)

    def _confirm(self, run, intent, remote_id):
        intent.update(state=CONFIRMED, remote_id=remote_id)
        self.store.put_intent(run, intent)
        return remote_id

    # --- milestones on the issue ----------------------------------------------

    def find_comment(self, hub, issue_number, mark):
        """Return the ID of the app's own comment that carries a mark, or None."""
        for comment in hub.comments(issue_number):
            user = comment.get("user") or {}
            if mark in (comment.get("body") or "") and user.get("login") == hub.bot:
                return comment["id"]
        return None

    def posted(self, run, hub, kind, head=None):
        """Return the ID of a milestone's comment if it is on the issue, or None. Nothing is posted.

        Raises Unconfirmed when it was begun and GitHub cannot say now.
        """
        step = step_of(kind, head)
        intent = self.store.intent(run, COMMENT, step)
        if intent is None:
            return None
        made = intent["remote_id"] if intent["state"] == CONFIRMED else self._look(
            run, intent, lambda: self.find_comment(hub, run.issue_number, marker(run.run_id, kind, head)))
        if made is not None:
            self._confirm(run, intent, made)
            run.milestones[step] = made
        return made

    def comment(self, run, hub, kind, body, head=None):
        """Post one milestone on the run's issue, once. Return the comment's ID.

        Raises ReportingFailed when it cannot be confirmed. That stops nothing
        by itself. The start, which work waits for, is posted by `started`.
        """
        made = self._post(run, hub, kind, body, head)
        run.milestones[step_of(kind, head)] = made
        return made

    def started(self, run, hub, body):
        """Post the start on the run's issue, once, and read it back from there. Return the comment's ID.

        It is among the run's milestones only once it was read back, and is
        then never asked about again. Raises ReportingFailed when it is not on
        the issue, and Unavailable or Denied when GitHub does not say: it is
        then looked for later, and not posted a second time.
        """
        if START in run.milestones:
            return run.milestones[START]
        made = self._post(run, hub, START, body)
        if hub.comment(made) is None:
            self._unsettled(run, self.store.intent(run, COMMENT, START))
            raise ReportingFailed(START, "unconfirmed")
        run.milestones[START] = made
        return made

    def _post(self, run, hub, kind, body, head=None):
        mark, step = marker(run.run_id, kind, head), step_of(kind, head)
        failed = None
        try:
            made = self.perform(
                run, COMMENT, step,
                write=lambda: hub.post_comment(run.issue_number, f"{body}\n\n{mark}"),
                probe=lambda: self.find_comment(hub, run.issue_number, mark),
                expected_head=head, expected_pr=(run.pr or {}).get("number"), milestone_marker=mark)
        except Blocked as blocked:
            failed = blocked
        if failed is not None:
            raise ReportingFailed(step, failed.reason, **failed.detail)
        return made
