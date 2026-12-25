"""Publishing one accepted unit: one commit, pushed and confirmed, before anything else is made.

The attempt proposes; this is the only place a commit of the implementation
is made. It takes a unit that `checkpoints.accept` passed and nothing else.

In order:

1. The branch on GitHub must be exactly where the run's record says it is.
   If someone else moved it, nothing is written.
2. One commit is made on top of that, through the Git Data API. A commit no
   branch points at is seen by nobody, so making it is not yet publishing.
3. What is about to be pushed is written on the run (`publishing`), so that a
   worker that dies here leaves a trace of exactly one commit to finish.
4. The branch is moved to the commit, never by force, through the journal:
   an update GitHub accepted without answering is confirmed by looking, and
   is not sent twice.
5. Only when the branch is confirmed at the commit is the commit recorded as
   published (`TaskCommit.order`, `created_sha`, `publication_status`), and
   the record of where the branch is (`ImplementationBranch.recorded_head`)
   moved. Until then no next commit is made.

A push GitHub refuses stops the run with nothing recorded. A push whose
outcome cannot be learned stops it with the commit still in hand; `settle`
finishes or confirms exactly that commit when the run is taken up again.
"""

from common.spec_implementation import Blocked
from common.spec_implementation import branch as branches
from common.spec_implementation import checkpoints, wording
from common.spec_implementation import journal as journals
from common.spec_implementation.github import Refused, Unavailable, Uncertain, required
from common.spec_implementation.state import Conflict

COMMIT = "commit"
PUSH = "push"
# Another worker has the run, or has this very step: it is theirs to finish, and nothing is stopped.
THEIRS = ("lease_lost", "in_progress")


def _move(workflow, run, hub):
    """Move the run's branch to the commit in hand, once. Return the commit's record. Raises Blocked."""
    held = run.publishing
    name, sha = run.branch["name"], held["sha"]

    def write():
        if hub.advance_branch(name, sha) != sha:
            raise Uncertain()  # GitHub answered, and not with this commit: look before believing anything
        return sha

    def probe():
        return sha if hub.branch_head(name) == sha else None

    try:
        workflow.journal.perform(run, branches.REF, branches.ref_step(held["order"]), write, probe,
                                 expected_head=sha)
    except Blocked as blocked:
        if blocked.reason in THEIRS:
            raise Conflict() from None
        if blocked.reason == "refused":
            # GitHub said no, so the branch is where it was and the commit is nobody's.
            run.publishing = None
            workflow.store.save(run)
        raise Blocked(PUSH, blocked.reason, order=held["order"], **blocked.detail) from None

    record = dict(held["record"], order=held["order"], created_sha=sha,
                  publication_status=journals.CONFIRMED, published_at=workflow.clock())
    run.commits.append(record)
    run.branch["recorded_head"] = sha
    run.last_observed_head = sha
    run.publishing = None
    return record


def publish(workflow, run, hub, unit, job):
    """Publish one accepted unit as the run's next commit. Return the commit's record.

    The caller holds the run and saves it afterwards. Raises Blocked when the
    run must stop, Unavailable when nothing was published and it may be asked
    for again, Denied when it may not be published for want of access, and
    Conflict when another worker has the run.
    """
    if not isinstance(unit, checkpoints.Unit) or not unit.changes:
        raise Blocked(checkpoints.STEP, "no_changes")
    if run.publishing:
        raise Blocked(PUSH, "push_unconfirmed")
    for path in unit.changes:
        why = checkpoints.refused(path, getattr(workflow, "protected", ()))
        if why:
            raise Blocked(checkpoints.STEP, why)
    name, parent = run.branch["name"], run.branch["recorded_head"]
    if unit.expected_parent != parent:
        raise Blocked(checkpoints.STEP, "stale_parent")
    if hub.settled(hub.branch_head(name)) != parent:
        raise Blocked(branches.STEP, branches.DIVERGED, branch=name)

    message = wording.commit_message(run.spec_dir, run.issue_number, unit.task_ids, unit.reference, unit.follow_up)
    try:
        with required(COMMIT):
            sha = hub.create_commit(parent, message, unit.changes)
    except Refused as refused:
        if refused.reason == "no_changes":  # written anew, and all of it as it was
            raise Blocked(checkpoints.STEP, "no_changes") from None
        raise Blocked(COMMIT, "refused", why=refused.reason) from None
    except Uncertain:
        raise Unavailable("unavailable") from None  # nothing a person could see was made

    run.publishing = {"order": len(run.commits) + 1, "sha": sha, "parent": parent,
                      "record": checkpoints.commit(unit, job)}
    workflow.store.save(run)
    return _move(workflow, run, hub)


def settle(workflow, run, hub):
    """Finish a publication that was begun and not confirmed. Return its record, or None when there is none.

    The branch may be at the commit in hand, which is then confirmed, or
    where it was before, from where it is moved. Anywhere else is someone
    else's doing, and the run stops.
    """
    held = run.publishing
    if not held:
        return None
    name = run.branch["name"]
    with required(PUSH):
        head = hub.settled(hub.branch_head(name))
    if head not in (held["sha"], held["parent"]):
        raise Blocked(branches.STEP, branches.DIVERGED, branch=name)
    return _move(workflow, run, hub)
