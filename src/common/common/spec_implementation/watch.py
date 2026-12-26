"""Following an open pull request until it is ready for review, and afterwards.

Nobody asks for this again. A tick comes back to every run
whose pull request is open (`follow`), every few minutes, and each time it
believes only what GitHub says then:

1. The pull request is still the run's own: open, from the run's branch, at
   the commit the run pushed last. A closed or merged one is no longer
   followed. A head somebody else pushed is reported and never adopted.
2. Its comments are read for requests to the app (`review`). A request that
   changed or was taken back loses the work in hand for it.
3. The required checks are read at that head (`checks`). What cannot be read
   is reported on the issue and stops the run; it is never taken for "no
   checks" or for a pass.

When the app is denied the pull request itself, or what a correction needs,
the run stops there. Nothing is called ready, and a correction that was not
begun for that reason is not spent.

Then, one thing at a time:

- a correction is in hand: wait for it. The next look is at its commit;
- a required check failed: the repository's own command is started once to
  correct it, through the same kind of attempt and the same publisher as
  the implementation. One attempt per failing check is kept on the run
  (`watch["attempts"]`), across looks, restarts and the corrective commit. If
  the check still fails afterwards, or the correction could not be made,
  that is reported on the issue and to the requester, and it is not tried
  again. Only a pass, and then a later failure, allows another attempt;
- a request waits and its author may still make it: the command is started
  for it, in its own mode, traceable to the comment;
- checks are pending: wait. Six hours pending on one head, and the requester
  is told and the run pauses until they say to resume;
- every required check passed, or it was read that none is required, and
  every earlier milestone is on the issue: the issue is told that the pull
  request is ready for review, once. A correction pushed after that makes the
  issue say readiness is pending for the new head, and ready again when that
  head has passed. The requester is told both, in that order;
- the requester is told the same where they asked, through the notices kept
  on the run (`notices`). GitHub is asked once more, right before each
  attempt, whether it still holds. What becomes of the message changes
  nothing here: it is not readiness, and it starts no work.

Ready for review is where the workflow's own work ends. It merges nothing.
An open pull request goes on being looked at, for requests and for checks
that are run again, without the readiness comment being repeated.

A failed check that is not required is named in what is reported. It is not
corrected and it is in nobody's way.
"""

import hashlib

from common.spec_implementation import (CLOSED, MODE_CI_CORRECTION, MODE_IMPLEMENTATION, MODE_REVIEW_CORRECTION,
                                        PAUSED, READY, WATCHING, Blocked, jobs)
from common.spec_implementation import branch as branches
from common.spec_implementation import checkpoints, checks, logs, notices, publisher, pull_requests, review, start
from common.spec_implementation import journal as journals
from common.spec_implementation.github import AccessDenied, required

WATCH_SECONDS = 5 * 60
PENDING_SECONDS = 6 * 60 * 60
STEP = "checks"

UNOBSERVABLE = "unobservable"
UNRESOLVED = "unresolved"


def _schedule(workflow, run, seconds=WATCH_SECONDS):
    """Come back after so long, or sooner when a notice is to be tried again before that."""
    now = workflow.clock()
    run.due_at, run.backoff = min(now + seconds, notices.next_at(run, now) or now + seconds), 0


def _in_hand(run):
    """Return the correction an attempt is at work on, or None."""
    job = run.job
    return job if job and not job.get("finished") and job["mode"] != MODE_IMPLEMENTATION else None


def _check_of(job):
    return (job.get("scope") or {}).get("check")


def _url(run):
    return (run.pr or {}).get("url")


# --- what is said on the issue -------------------------------------------------------


def _blocker(workflow, run, hub, head, reason, check=None, **more):
    """Say on the issue what stands in the way of readiness, once for this head and this reason."""
    of = f"{head}:{reason}"
    if check is not None:
        # A check's name can hold anything. What marks the comment is a digest of it.
        of += f":{hashlib.sha256(check.encode('utf-8')).hexdigest()[:12]}"
    return pull_requests.report(workflow, run, hub, journals.BLOCKER, of,
                                dict(more, reason=reason, check=check, head=head))


def _retry(workflow, run, hub, head):
    """Try again each milestone that is not confirmed on the issue, except readiness.

    Readiness is said by `_ready`, and only while it holds. One that was
    meant for a head that is no longer the head is dropped.
    """
    for held in list(run.unreported):
        kind, of = held.get("kind"), held.get("head")
        if kind in (journals.READY, journals.READINESS_PENDING) and of not in (None, head):
            run.unreported.remove(held)
        elif kind != journals.READY:
            pull_requests.report(workflow, run, hub, kind, of, held.get("detail"))


def _ours(run, pull, head):
    """Say whether a pull request is still the run's own: from its branch, at its commit, into main."""
    theirs = pull.get("head") or {}
    return (theirs.get("sha") == head and theirs.get("ref") == run.branch["name"]
            and (pull.get("base") or {}).get("ref") == pull_requests.BASE)


def _ready(workflow, run, hub, head, snapshot):
    """Say that the pull request is ready for review, once for this head, when everything before is confirmed."""
    watch = run.watch
    if watch.get("ready_head") != head:
        if journals.PR_OPENED not in run.milestones or any(held.get("kind") != journals.READY
                                                           for held in run.unreported):
            return  # the issue does not yet show what came before: nothing is called complete
        if (watch.get("saying_ready") or {}).get("head", head) != head:
            return  # whether the issue called an earlier head ready is not known yet, and comes first
        # The first is the run's completion. One after a correction is of that correction's head.
        of = head if watch.get("ready_steps") else None
        detail = {"head": head, "required": list(snapshot["required_contexts"]),
                  "optional_failures": list(snapshot["optional_failures"])}
        # What is about to be said is written down first, so that whoever comes next knows what to look for.
        watch["saying_ready"] = {"of": of, "head": head, "optional_failures": detail["optional_failures"]}
        workflow.store.save(run)
        if not pull_requests.report(workflow, run, hub, journals.READY, of, detail):
            return
        _confirmed_ready(workflow, run)
        workflow.store.save(run)
        logs.outcome("ready_for_review", run, head=head, pull=run.pr["number"], required=len(detail["required"]),
                     optional=len(detail["optional_failures"]))
    run.state = READY
    notice = notices.due(run, notices.READY, workflow.clock())
    if notice is not None and notice["head"] == head and _holds(workflow, run, hub, head):
        notices.send(workflow, run, notice)


def _confirmed_ready(workflow, run):
    """The issue says what `saying_ready` holds. Keep that, and that the requester is to be told, for one write.

    `confirmed_ready` is the head the issue last called ready, for as long as
    nothing took that back. It says nothing of whether the requester heard.
    """
    watch = run.watch
    said, watch["saying_ready"] = watch["saying_ready"], None
    step, head = journals.step_of(journals.READY, said["of"]), said["head"]
    steps = watch.setdefault("ready_steps", [])
    if step not in steps:
        steps.append(step)
    watch["ready_head"], watch["confirmed_ready"], run.state = head, head, READY
    notices.record(run, notices.READY, step, head, workflow.clock(), optional_failures=said["optional_failures"])


def _recover(workflow, run, hub):
    """Find out whether a readiness that was about to be said is on the issue, when nothing here says so.

    The worker that posted it may have been gone before it could write that
    down, and what follows depends on it: a correction takes back what the
    issue said. If GitHub cannot say now, it is asked again on the next look.
    """
    said = run.watch.get("saying_ready")
    if not said:
        return
    try:
        there = workflow.journal.posted(run, hub, journals.READY, said["of"]) is not None
    except journals.Unconfirmed:
        return
    if not there:
        run.watch["saying_ready"] = None  # it is said again if it holds
        return
    step = journals.step_of(journals.READY, said["of"])
    run.unreported = [held for held in run.unreported if held.get("step") != step]
    _confirmed_ready(workflow, run)
    if said["head"] != run.branch["recorded_head"]:
        _take_back(workflow, run)


def _take_back(workflow, run):
    """The head moved on from one the issue called ready. Keep what the issue and the requester are owed for it."""
    watch, head = run.watch, run.branch["recorded_head"]
    watch["ready_head"], run.state = None, WATCHING
    if watch.get("ready_steps"):
        pull_requests.owe(run, journals.READINESS_PENDING, head, {"head": head}, workflow.clock())
    if watch.get("confirmed_ready"):
        watch["confirmed_ready"] = None
        notices.record(run, notices.WITHDRAWN, journals.step_of(journals.READINESS_PENDING, head), head,
                       workflow.clock())


def _pull(run, hub):
    """Return the run's pull request as GitHub has it now, or None. Raises Blocked when the app may not see it."""
    with required(pull_requests.STEP):
        return hub.settled(hub.pull(run.pr["number"]))


def _holds(workflow, run, hub, head):
    """Ask GitHub whether the pull request is, right now, still open, the run's own, and passed at this head."""
    pull = _pull(run, hub)
    if pull is None or pull.get("state") != pull_requests.OPEN or not _ours(run, pull, head):
        return False
    try:
        return checks.satisfied(checks.observe(hub, pull, head, workflow.clock()))
    except checks.Unobservable:
        return False  # the next look finds the same, and says so


def withdraw(workflow, run):
    """Tell the requester that the pull request is no longer ready, if that is due."""
    notices.tell(workflow, run, notices.WITHDRAWN)


def only_tell(workflow, run):
    """Send what a paused or stopped run still owes the requester. The pull request is not looked at."""
    notices.abandoned(run)
    withdraw(workflow, run)
    workflow.store.save(run)


def _unresolved(workflow, run, hub, head, check):
    """Report a required check that fails and will not be corrected again, once for this head."""
    attempt = run.watch["attempts"][check]
    reported = attempt.setdefault("reported", [])
    if head in reported:
        return
    run.watch["ready_head"] = None  # whatever was said of this head no longer holds
    posted = _blocker(workflow, run, hub, head, UNRESOLVED, check,
                      failure=(attempt.get("failure") or {}).get("reason"))
    logs.outcome("check_unresolved", run, check=check, head=head, pull=run.pr["number"],
                 reason=(attempt.get("failure") or {}).get("reason"))
    if workflow.tell(run, "check_unresolved", check=check, pull=_url(run), reported=posted):
        reported.append(head)
        workflow.store.save(run)


# --- corrections ----------------------------------------------------------------------


def _room(workflow):
    """Raise NoRoom when another attempt is under way here: what is to be corrected keeps its turn."""
    if workflow.executor is not None and not workflow.executor.free():
        raise start.NoRoom()


def _dispatch(workflow, run, hub, mode, head, scope, issued):
    """Start the repository's command for one correction, on the head as it is. Return the job.

    issued(job) records whose job it is before an attempt can ask for it.
    Raises Blocked when it cannot be started.
    """
    start.able(workflow)
    skill, archive = start.fetched(hub, head)
    job = jobs.issue(run, mode, head, skill, workflow.clock(), scope=scope)
    run.job = job
    issued(job)
    _schedule(workflow, run)
    workflow.store.save(run)
    if not workflow.executor.start(run, job, archive):
        job["finished"] = True
        raise Blocked("launch", "attempt_unavailable")
    logs.outcome("correction_started", run, mode=mode, job_id=job["job_id"], head=head,
                 check=scope.get("check"), comment=(scope.get("reference") or {}).get("comment"))
    return job


def _correct_check(workflow, run, hub, head, check):
    """Spend the one attempt at a failing required check. Return whether it was started.

    Without the access it needs, it was not tried: it is not spent, and the run stops.
    """
    _room(workflow)  # an attempt that could not even be begun is not spent
    attempt = {"failed_head": head, "at": workflow.clock(), "job_id": None, "passed_since": False,
               "failure": None, "corrective_head": None, "reported": []}
    before = run.watch["attempts"].get(check)
    run.watch["attempts"][check] = attempt  # spent from here on, whatever becomes of it
    try:
        _dispatch(workflow, run, hub, MODE_CI_CORRECTION, head,
                  {"reference": {"check": check}, "check": check, "head": head},
                  lambda job: attempt.update(job_id=job["job_id"]))
    except AccessDenied:
        run.watch["attempts"].pop(check)
        if before is not None:
            run.watch["attempts"][check] = before
        raise
    except Blocked as blocked:
        attempt["failure"] = {"step": blocked.step, "reason": blocked.reason}
        workflow.store.save(run)
        return False
    return True


def _carry_out(workflow, run, hub, head):
    """Start the command for the oldest request that still stands. Return whether it was started."""
    now = workflow.clock()
    if review.waiting(run):
        _room(workflow)
    for record in review.waiting(run):
        try:
            _, proof = review.verify(run, hub, record, now)
        except review.Discarded as discarded:
            review.discard(run, record, discarded.reason)
            logs.outcome("request_discarded", run, comment=record["comment_id"], reason=discarded.reason)
            continue
        record.update(eligibility_proof=proof, eligibility_observed_at=now)
        try:
            _dispatch(workflow, run, hub, MODE_REVIEW_CORRECTION, head,
                      {"reference": {"comment": record["comment_id"]}, "head": head},
                      lambda job: record.update(application_state=review.EXECUTING, job_id=job["job_id"]))
        except AccessDenied:
            raise  # the request stands, and waits until the run can go on
        except Blocked as blocked:
            _not_applied(workflow, run, record, blocked.reason)
            continue
        return True
    return False


def _not_applied(workflow, run, record, reason):
    review.discard(run, record, reason, state=review.FAILED)
    workflow.store.save(run)
    workflow.tell(run, "directive_failed", comment=record["comment_id"], reason=reason, pull=_url(run))


def authorize(workflow, run, unit, hub):
    """Stand before the publication of a correction. Return only when it may be published.

    A check's correction must be the one attempt in hand for that check, and
    the pull request still open. A request's correction is published only if the comment and its author's
    right are confirmed by GitHub now, whether or not anything changed since
    the work began: otherwise the work is dropped (`review.Discarded`) and
    the run goes on.
    """
    job, now = run.job, workflow.clock()
    if job["mode"] == MODE_CI_CORRECTION:
        attempt = (run.watch.get("attempts") or {}).get(_check_of(job))
        if not attempt or attempt.get("job_id") != job["job_id"] or unit.reference != {"check": _check_of(job)}:
            raise Blocked(checkpoints.CORRECTION, "not_authorized")
        pull = _pull(run, hub)
        if pull is None or pull.get("state") != pull_requests.OPEN:
            raise Blocked(checkpoints.CORRECTION, "closed")  # the next look finds the same, and stops following it
        return
    record = review.of_job(run, job)
    if record is None or record.get("job_id") != job["job_id"] or record["application_state"] != review.EXECUTING:
        job["finished"] = True
        workflow.store.save(run)
        raise review.Discarded(review.EDITED)
    try:
        _, proof = review.verify(run, hub, record, now)
    except review.Discarded as discarded:
        review.discard(run, record, discarded.reason)
        workflow.store.save(run)
        logs.outcome("request_discarded", run, comment=record["comment_id"], reason=discarded.reason,
                     job_id=job["job_id"])
        raise
    record.update(eligibility_proof=proof, eligibility_observed_at=now)


def failed(workflow, run, job, reason, step=checkpoints.CORRECTION):
    """A correction could not be made, or what it proposed was refused. The run goes on being followed."""
    job["finished"] = True
    record = None
    if job["mode"] == MODE_CI_CORRECTION:
        attempt = run.watch.setdefault("attempts", {}).get(_check_of(job))
        if attempt is not None and attempt.get("job_id") == job["job_id"]:
            attempt["failure"] = {"step": step, "reason": reason}
    else:
        record = review.of_job(run, job)
        if record is not None and record.get("job_id") == job["job_id"]:
            review.discard(run, record, reason, state=review.FAILED)
    run.due_at, run.backoff = workflow.clock(), 0  # what follows from it is decided on the next look
    workflow.store.save(run)
    logs.outcome("correction_failed", run, mode=job["mode"], job_id=job["job_id"], step=step, reason=reason,
                 check=_check_of(job), comment=((job.get("scope") or {}).get("reference") or {}).get("comment"))
    if record is not None:
        workflow.tell(run, "directive_failed", comment=record["comment_id"], reason=reason, pull=_url(run))


def corrected(workflow, run, hub):
    """A correction was published. What was known of the old head is not known of the new one.

    If the issue had called the old head ready, that is withdrawn, on the
    issue and to the requester, whether or not the requester ever heard of it.

    The job's end and all that follows from it are one write: cut off before
    it, the next look does this again, and after it, nothing is missing.
    """
    job, head, watch = run.job, run.branch["recorded_head"], run.watch
    _recover(workflow, run, hub)
    job["finished"] = True
    run.pr["observed_head_sha"], run.pr["test_merge_sha"] = head, None
    watch["snapshot"], watch["pending_since"] = None, None
    if job["mode"] == MODE_CI_CORRECTION:
        attempt = (watch.get("attempts") or {}).get(_check_of(job))
        if attempt is not None:
            attempt["corrective_head"] = head
    else:
        record = review.of_job(run, job)
        if record is not None:
            record.update(application_state=review.APPLIED, correction_commit=head, reason=None)
    _take_back(workflow, run)
    run.due_at, run.backoff = workflow.clock(), 0
    workflow.store.save(run)
    logs.outcome("correction_published", run, mode=job["mode"], job_id=job["job_id"], sha=head,
                 pull=run.pr["number"])
    if watch.get("ready_steps"):
        # Readiness was reported, for a head that is no longer the head. The issue is told before anything else,
        # and the requester on the next look.
        pull_requests.report(workflow, run, hub, journals.READINESS_PENDING, head, {"head": head})


# --- the scheduled look -----------------------------------------------------------------


def _settle(workflow, run, hub):
    """Finish a correction's publication that was cut short, so that the head is known.

    It may have been cut short before the commit was confirmed on the branch,
    or after, when it was acknowledged and nothing had followed from it yet.
    """
    from common.spec_implementation import delivery
    job = run.job
    if run.publishing:
        record = publisher.settle(workflow, run, hub)
        if job and record.get("job_id") == job["job_id"]:
            job["acks"].append(checkpoints.acknowledgement(job, record))
        workflow.store.save(run)
    if _in_hand(run) and delivery.completed(run, job):
        corrected(workflow, run, hub)


def _closed(workflow, run, pull):
    """The pull request was closed or merged by someone. It is no longer followed, and nothing more is done."""
    if run.job and not run.job.get("finished"):
        run.job["finished"] = True
    for record in run.directives.values():
        if record["application_state"] in review.OPEN:
            review.discard(run, record, review.CLOSED)
    merged = bool(pull.get("merged") or pull.get("merged_at"))
    run.pr["state"] = "merged" if merged else "closed"
    run.state, run.due_at = CLOSED, None
    notices.supersede(run, notices.READY, notices.WITHDRAWN, notices.STARTED)
    workflow.store.save(run)
    logs.outcome("pull_request_closed", run, pull=run.pr["number"], merged=merged)
    if not run.watch.get("closed_told") and workflow.tell(run, "closed", pull=_url(run), merged=merged):
        run.watch["closed_told"] = True
        workflow.store.save(run)


def _pause(workflow, run, head):
    """Checks were pending on one head for six hours. Say so, and wait to be told to go on."""
    run.watch["paused"] = {"head": head, "at": workflow.clock()}
    run.state, run.due_at = PAUSED, None
    workflow.store.save(run)
    logs.outcome("paused", run, head=head, pull=run.pr["number"], reason="checks_pending")
    workflow.tell(run, "checks_pending", pull=_url(run), hours=PENDING_SECONDS // 3600)


def follow(workflow, run):
    """Look at a run whose pull request is open. The caller holds the run.

    Raises Blocked when the run must stop, having said why on the issue, and
    Unavailable when GitHub could not be asked just now.
    """
    from common.spec_implementation import delivery
    hub, now, watch = workflow.recorded(run), workflow.clock(), run.watch
    notices.abandoned(run)
    _settle(workflow, run, hub)

    pull = _pull(run, hub)
    if pull is None:
        raise Blocked(pull_requests.STEP, "missing", pull=run.pr["number"])
    if pull.get("state") != pull_requests.OPEN:
        _closed(workflow, run, pull)
        return
    head = run.branch["recorded_head"]
    if not _ours(run, pull, head):
        # Somebody else's commit is not this run's work: it is reported, and not taken over.
        logs.outcome("pull_request_changed", run, pull=run.pr["number"], head=head, reason=branches.DIVERGED)
        _blocker(workflow, run, hub, head, branches.DIVERGED)
        raise Blocked(pull_requests.STEP, branches.DIVERGED, pull=run.pr["number"])
    run.pr["observed_head_sha"], run.last_observed_head = head, head
    _recover(workflow, run, hub)
    _retry(workflow, run, hub, head)
    withdraw(workflow, run)
    notices.tell(workflow, run, notices.STARTED)

    job = _in_hand(run)
    why = delivery.lapsed(workflow, run, job) if job is not None else None
    if why is not None:
        workflow.store.end_attempt(run, job["job_id"])
        failed(workflow, run, job, why, step="implement" if job.get("invoked") else "invoke")
    review.scan(run, hub, pull, now)
    for record in run.directives.values():
        if record["application_state"] == review.EXECUTING and review._job_of(run, record) is None:
            review.discard(run, record, "interrupted", state=review.FAILED)  # its attempt is gone
    job = _in_hand(run)  # a request that was dropped took its job with it

    try:
        snapshot = checks.observe(hub, pull, head, now)
    except checks.Unobservable as unobservable:
        workflow.store.save(run)
        logs.outcome("checks_unobservable", run, pull=run.pr["number"], head=head, why=unobservable.reason)
        _blocker(workflow, run, hub, head, UNOBSERVABLE)
        raise Blocked(STEP, UNOBSERVABLE, why=unobservable.reason) from None
    watch["snapshot"], run.pr["test_merge_sha"] = snapshot, snapshot["test_merge_sha"]
    attempts = watch.setdefault("attempts", {})
    for check, outcome in snapshot["outcomes"].items():
        if outcome == checks.PASS and check in attempts and not (job and _check_of(job) == check):
            attempts[check]["passed_since"] = True  # a later failure of it is a new failure

    if job is not None:
        _schedule(workflow, run)
        workflow.store.save(run)
        return  # one correction at a time: what it publishes is looked at next

    failing = checks.failing(snapshot)
    for check in failing:
        attempt = attempts.get(check)
        if (attempt is None or attempt.get("passed_since")) and _correct_check(workflow, run, hub, head, check):
            return
        _unresolved(workflow, run, hub, head, check)
    if _carry_out(workflow, run, hub, head):
        return

    if failing:
        run.state = WATCHING
    elif snapshot["state"] == checks.PENDING and watch.get("ready_head") != head:
        since = watch.get("pending_since")
        if not since or since.get("head") != head:
            watch["pending_since"] = {"head": head, "at": now}
        elif now - since["at"] >= PENDING_SECONDS:
            _pause(workflow, run, head)
            return
    elif checks.satisfied(snapshot):
        watch["pending_since"] = None
        _ready(workflow, run, hub, head, snapshot)
    _schedule(workflow, run)
    workflow.store.save(run)
    logs.outcome("pull_request_looked_at", run, pull=run.pr["number"], head=head, checks=snapshot["state"],
                 required=len(snapshot["required_contexts"]), optional=len(snapshot["optional_failures"]))


def resume(workflow, run):
    """The requester said to go on following a paused run. The six hours begin again."""
    run.watch["pending_since"], run.watch["paused"] = None, None
    run.state, run.due_at, run.backoff = WATCHING, workflow.clock(), 0
    workflow.store.save(run)
    logs.outcome("resumed", run, pull=(run.pr or {}).get("number"))
