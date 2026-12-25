"""Opening the run's pull request, once, and recording it on the issue.

Review opens only on receipts, never on an attempt's word alone:

- the run holds an accepted, validated completion;
- every commit of the run is confirmed on the branch, and none is half
  published;
- the branch on GitHub is at the last of those commits now.

The pull request is opened against `main`, from the run's own branch in the
same repository, through the journal: if GitHub accepted it and the answer
was lost, the pull request is found and not opened a second time. One that
someone else opened from the branch is not the run's and is never adopted.

What is kept of it is the data model's `ImplementationPR`, as the run's `pr`:
`id` (pr_id), `number` (pr_number), `url` (pr_url), `base_ref`, `head_ref`,
`observed_head_sha` and `state`.

Then the issue is told, with the link. That comment is a milestone: it is
posted once, found again by its marker, and when it cannot be confirmed the
requester is told so and the run goes on being followed. The pull request
being open is never reported as the work being complete.
"""

from common.spec_implementation import WATCHING, Blocked
from common.spec_implementation import branch as branches
from common.spec_implementation import journal as journals
from common.spec_implementation import logs, wording
from common.spec_implementation.github import required
from common.spec_implementation.state import Conflict

STEP = "pull_request"
BASE = "main"
OPEN = "open"
LEASE_LOST = "lease_lost"


def ready(run):
    """Check the receipts review opens on. Raises Blocked when one is missing."""
    if not run.completion:
        raise Blocked(STEP, "not_complete")
    if run.publishing:
        raise Blocked(STEP, "push_unconfirmed")
    if not run.commits or any(held.get("publication_status") != journals.CONFIRMED for held in run.commits):
        raise Blocked(STEP, "nothing_pushed")
    head = run.branch["recorded_head"]
    if run.commits[-1]["created_sha"] != head or run.completion.get("head") != head:
        raise Blocked(STEP, "head_changed")
    return head


def _record(run, pull, head, now):
    """Return the run's record of its pull request, checked to be the one that was meant. Raises Blocked."""
    number = pull.get("number")
    base, source = pull.get("base") or {}, pull.get("head") or {}
    if pull.get("state") != OPEN:
        raise Blocked(STEP, "closed", pull=number)
    if base.get("ref") != BASE or source.get("ref") != run.branch["name"] \
            or (source.get("repo") or {}).get("id") != run.repository_id \
            or (base.get("repo") or {}).get("id") != run.repository_id or source.get("sha") != head:
        raise Blocked(STEP, "not_as_opened", pull=number)
    return {"id": pull["id"], "number": number, "url": pull.get("html_url"), "base_ref": BASE,
            "head_ref": run.branch["name"], "observed_head_sha": head, "state": OPEN,
            "test_merge_sha": None, "opened_at": now}


@required(STEP)
def open_pull(workflow, run, hub):
    """Open the run's pull request and report it. Return the run's record of it.

    Raises Blocked when it may not or cannot be opened, or the app is denied
    what that needs, and Unavailable when GitHub could not be read just now:
    nothing is half done then, and it can be asked for again.
    """
    if run.pr is None:
        head = ready(run)
        name = run.branch["name"]
        found = branches.discover(hub, name)
        if found["head"] != head:
            raise Blocked(branches.STEP, branches.DIVERGED, branch=name)
        opening = any(intent.get("action") == branches.PULL for intent in workflow.store.intents(run))
        for pull in found["pulls"]:
            if not (opening and pull["author"] == hub.bot):
                raise Blocked(STEP, branches.NOT_OWNED, pull=pull["number"])

        def write():
            return hub.open_pull(wording.pull_title(run.spec_dir, run.issue_number), name, BASE,
                                 wording.pull_body(run))["number"]

        def probe():
            mine = [pull["number"] for pull in hub.open_pulls(name)
                    if (pull.get("user") or {}).get("login") == hub.bot]
            return mine[0] if mine else None

        try:
            number = workflow.journal.perform(run, branches.PULL, branches.PULL, write, probe, expected_head=head)
        except Blocked as blocked:
            if blocked.reason == LEASE_LOST:
                raise Conflict() from None  # another worker has the run, and the pull request with it
            raise Blocked(STEP, blocked.reason, **blocked.detail) from None
        pull = hub.settled(hub.pull(number))
        if pull is None:
            raise Blocked(STEP, "missing", pull=number)
        run.pr = _record(run, pull, head, workflow.clock())
        run.last_observed_head = head
        run.state, run.due_at, run.backoff, run.blocker = WATCHING, workflow.clock(), 0, None
        workflow.store.save(run)

    reported = report(workflow, run, hub, journals.PR_OPENED)
    workflow.tell(run, "pr_opened", pull=run.pr["url"], reported=reported)
    return run.pr


# --- milestones on the issue ------------------------------------------------------


def owe(run, kind, head, detail, now, reason="interrupted"):
    """Keep on the run that a milestone is still to be posted on the issue. Return what is kept of it.

    For a caller that saves it together with what the milestone is about: cut
    off before `report` has posted it, the next look still does.
    """
    step = journals.step_of(kind, head)
    held = next((held for held in run.unreported if held.get("step") == step), None)
    if held is None:
        held = {"kind": kind, "head": head, "step": step, "at": now, "told": False, "detail": dict(detail or {})}
        run.unreported.append(held)
    held["reason"] = reason
    return held


def report(workflow, run, hub, kind, head=None, detail=None):
    """Post one milestone on the issue, once. Return whether it is confirmed there.

    `head` tells apart milestones of one kind: a commit, or a commit and what
    it is about. `detail` is what the comment says besides: names and
    commits, kept with a milestone that has to be tried again.

    When it cannot be confirmed, that is kept on the run and the requester is
    told, once. Nothing else is stopped by it.
    """
    step = journals.step_of(kind, head)
    failed = None
    try:
        workflow.journal.comment(run, hub, kind, wording.milestone_comment(kind, run, detail), head)
    except journals.ReportingFailed as reporting:
        failed = reporting
    if failed is None:
        run.unreported = [held for held in run.unreported if held.get("step") != step]
        workflow.store.save(run)
        return True
    if failed.reason == LEASE_LOST:
        raise Conflict()
    logs.outcome("milestone_unreported", run, milestone=kind, reason=failed.reason)
    held = owe(run, kind, head, detail, workflow.clock(), failed.reason)
    workflow.store.save(run)
    if not held["told"] and workflow.tell(run, "milestone_unreported", milestone=kind, reason=failed.reason,
                                          pull=(run.pr or {}).get("url")):
        held["told"] = True
        workflow.store.save(run)
    return False

