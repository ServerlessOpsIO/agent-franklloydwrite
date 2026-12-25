"""From the command's work to an open pull request: taking results, in order, and opening review.

An attempt reports one unit of work at a time and holds the command until the
unit is acknowledged. For each result, while the run is held:

1. A result that was already published is acknowledged again, as it was. A
   publication that was cut short is finished first.
2. The result is checked (`checkpoints`), and what passes is published as one
   commit (`publisher`). The acknowledgement names that commit, which is what
   the attempt builds its next unit on. So the units are published in the
   order they were made, each confirmed before the next exists.
3. When the command says it is done, and every planned task is marked done
   at the head that was published, the run holds its completion and the pull
   request is opened (`pull_requests`), with the issue told.

How a result can end:

- acknowledged: published, and the attempt may go on;
- not yet (`None`): GitHub could not be read or reached before anything a
  person could see was made; the attempt asks again, and nothing is repeated;
- stopped: the run is blocked, with the step and the reason, and what was
  confirmed until then stays as it is. So it is when the app is denied what
  publishing needs: that is not asked again. A failed push leaves no pull request;
  a pull request that cannot be opened leaves no milestone.

An open pull request is the end of delivery and not of the work: the run goes
on to have its checks followed (`watch`), and nothing here calls it complete.

Corrections come the same way, from the same command, after the pull request
is open: one unit of changes for one failing check or one review request.
They are checked and published here like any other unit, after `watch` has
said that this one may be. A correction that cannot be made, or that
proposes what may not be written, ends that correction and not the run: the
pull request goes on being followed. Only what would stop any publication (a
branch that moved, a push GitHub refused, access that is denied) stops the run.
"""

from common.spec_implementation import MODE_IMPLEMENTATION, WATCHING, Blocked, jobs
from common.spec_implementation import checkpoints, logs, notices, publisher, pull_requests, watch
from common.spec_implementation.github import AccessDenied, Unavailable, required


class NotPublished(Blocked):
    """A correction was refused. Its work is dropped and the run goes on."""


def _reload(workflow, run):
    """Drop what a step changed in memory before it stopped: the run is as it is stored."""
    held = workflow.store.again(run)
    if held is not None:
        vars(run).update(vars(held))


def _acknowledge(workflow, run, record):
    """Record a published commit's acknowledgement on the job it was made for, and return it."""
    job = run.job
    if not job or record.get("job_id") != job["job_id"]:
        workflow.store.save(run)
        return None
    ack = checkpoints.acknowledgement(job, record)
    job["acks"].append(ack)
    workflow.store.save(run)
    logs.outcome("unit_published", run, mode=record["mode"], job_id=job["job_id"], order=record["order"],
                 sha=record["created_sha"], tasks=len(record["task_ids"]))
    return ack


def _nothing_to_publish(workflow, run, unit):
    """Acknowledge a completion that proposes no further change."""
    head = run.branch["recorded_head"]
    ack = {"job_id": run.job["job_id"], "order": len(run.commits), "sha": head, "parent": head,
           "task_ids": [], "status": unit.status, "digest": None, "claimed": []}
    run.job["acks"].append(ack)
    workflow.store.save(run)
    return ack


def _complete(workflow, run, hub):
    """Take the command's validated completion, and open review. Raises Blocked."""
    job, head, now = run.job, run.branch["recorded_head"], workflow.clock()
    if job["mode"] != MODE_IMPLEMENTATION:
        watch.corrected(workflow, run, hub)
        return
    if not run.completion or run.completion.get("head") != head:
        # Read from what was published, not from what the attempt said of it.
        with required("publish"):
            tasks = hub.settled(hub.file(checkpoints.tasks_path(run), head))
        checkpoints.finished(run, tasks)
        run.completion = {"job_id": job["job_id"], "head": head, "validated_at": now, "commits": len(run.commits)}
    job["finished"] = True
    run.due_at, run.backoff = now, 0
    workflow.store.save(run)
    logs.outcome("work_complete", run, job_id=job["job_id"], commits=len(run.commits), head=head)
    try:
        _open(workflow, run, hub)
    except Unavailable:
        _reload(workflow, run)  # all of it is pushed; the next tick opens the pull request


def _open(workflow, run, hub):
    pull = pull_requests.open_pull(workflow, run, hub)
    logs.outcome("pull_request_opened", run, pull=pull["number"], head=pull["observed_head_sha"],
                 commits=len(run.commits))


def _accepted(workflow, run, hub, result, before):
    """Return the unit a result proposes, checked and, for a correction, allowed now. Raises Blocked."""
    job = run.job
    try:
        unit = checkpoints.accept(run, job, result, result["proposal"], before,
                                  workflow.protected)
        if unit.mode != MODE_IMPLEMENTATION:
            # A correction is published only for a check or a request that stands, as GitHub has it now.
            watch.authorize(workflow, run, unit, hub)
        return unit
    except AccessDenied:
        raise  # nothing is wrong with the correction, and no other could be published either
    except Blocked as refused:
        if job["mode"] == MODE_IMPLEMENTATION:
            raise
        watch.failed(workflow, run, job, refused.reason, step=refused.step)
        logs.outcome("correction_refused", run, mode=job["mode"], job_id=job["job_id"], step=refused.step,
                     reason=refused.reason)
        raise NotPublished(refused.step, refused.reason, **refused.detail) from None


def _published(workflow, run, hub, unit):
    """Publish an accepted unit. Return the commit's record. A correction that changes nothing is refused."""
    job = run.job
    try:
        return publisher.publish(workflow, run, hub, unit, job)
    except Blocked as blocked:
        if job["mode"] == MODE_IMPLEMENTATION or (blocked.step, blocked.reason) != (checkpoints.STEP, "no_changes"):
            raise
        watch.failed(workflow, run, job, blocked.reason)
        raise NotPublished(checkpoints.CORRECTION, blocked.reason) from None


def _taken(workflow, run, job, result):
    """Publish what a result holds, and what follows from it. Return its acknowledgement."""
    hub = workflow.recorded(run)
    ack = checkpoints.duplicate(job, result)
    if ack is None and run.publishing:
        _acknowledge(workflow, run, publisher.settle(workflow, run, hub))
        ack = checkpoints.duplicate(run.job, result)
    if ack is None:
        before = hub.settled(hub.file(checkpoints.tasks_path(run), run.branch["recorded_head"]))
        unit = _accepted(workflow, run, hub, result, before)
        if unit.changes:
            ack = _acknowledge(workflow, run, _published(workflow, run, hub, unit))
        else:
            ack = _nothing_to_publish(workflow, run, unit)
    if result["status"] == jobs.COMPLETE:
        _complete(workflow, run, hub)
    return ack


def result(workflow, run, job, result):
    """Take an attempt's result for a held run. Return its acknowledgement, or None for "ask again".

    Raises Blocked when the result cannot be published or review cannot be
    opened: the run is stopped, unless it was a correction that was refused
    (NotPublished). Raises review.Discarded when a request's correction is no
    longer good: nothing is published and the run goes on.
    """
    if result["status"] == jobs.BLOCKED:
        blocker = result["blocker"]
        if job["mode"] != MODE_IMPLEMENTATION:
            # The command could not make a correction. That is reported; the pull request is still followed.
            watch.failed(workflow, run, job, blocker["reason"], step=blocker["step"])
            return {"job_id": job["job_id"], "blocked": True}
        # A blocker met after the command was started is the command's own; before, the attempt's.
        workflow.stop(run, Blocked(blocker["step"], blocker["reason"]),
                      source="skill" if job.get("invoked") else "attempt")
        return {"job_id": job["job_id"], "blocked": True}

    try:
        with required("publish"):
            return _taken(workflow, run, job, result)
    except Unavailable as unavailable:
        _reload(workflow, run)
        logs.outcome("result_held", run, job_id=job["job_id"], reason=unavailable.reason)
        return None
    except Blocked as blocked:
        if not isinstance(blocked, NotPublished):
            workflow.stop(run, blocked)
        raise


# --- what a tick does with a run ------------------------------------


def follow(workflow, run):
    """Look at a run that is implementing. The caller holds the run.

    One whose work is all pushed and whose pull request is not open yet gets
    its pull request. Any other is waiting on its attempt, for as long as that
    is alive. A message about the start that did not arrive is tried again
    meanwhile, and changes nothing about either.
    """
    notices.abandoned(run)
    notices.tell(workflow, run, notices.STARTED)
    if run.completion and run.pr is None:
        _open(workflow, run, workflow.recorded(run))
        return
    job = run.job
    if job is None or job.get("finished"):
        raise Blocked("implement", "no_job")
    why = lapsed(workflow, run, job)
    if why is None:
        until = min(job["expires_at"], workflow.store.alive_until(run, job["job_id"]))
        run.due_at, run.backoff = min(until, notices.next_at(run, workflow.clock()) or until), 0
        workflow.store.save(run)
        return
    _taken_over(workflow, run, job, why)


def lapsed(workflow, run, job):
    """Return why an attempt is over that never said so, or None while it is alive and has time."""
    if job["expires_at"] <= workflow.clock():
        return "time_limit"
    return None if workflow.store.alive(run, job["job_id"]) else "interrupted"


def _taken_over(workflow, run, job, why):
    """An attempt is gone. Settle what it left, from what GitHub has, and do none of its work again.

    A commit that was made and not confirmed is confirmed or pushed. If that,
    or what was acknowledged before, was the end of the work, the pull request
    is opened. Otherwise the run stops with what is confirmed, and goes on
    only when the requester says so. The command is not started again here.
    """
    hub = workflow.recorded(run)
    if run.publishing:
        _acknowledge(workflow, run, publisher.settle(workflow, run, hub))
    workflow.store.end_attempt(run, job["job_id"])
    if completed(run, job):
        logs.outcome("attempt_taken_over", run, job_id=job["job_id"], reason=why, commits=len(run.commits))
        _complete(workflow, run, hub)
        return
    raise Blocked("implement" if job.get("invoked") else "invoke", why)


def completed(run, job):
    """Say whether the job's validated end is published, and all that is missing is what comes after it."""
    last = job["acks"][-1] if job.get("acks") else {}
    return last.get("status") == jobs.COMPLETE and last.get("sha") == run.branch["recorded_head"]


def owed(run):
    """Say whether a stopped run has something to deliver: a commit, a pull request, or one to go on following."""
    return bool(run.publishing or run.completion or run.pr)


def resume(workflow, run, hub):
    """Take up what a stopped run had begun to deliver. Return whether no attempt is needed any more.

    A commit that was made and not confirmed is confirmed or pushed. A run
    whose work was all pushed goes on to its pull request, and one whose pull
    request is open goes back to being followed. Nothing is made twice.
    """
    if publisher.settle(workflow, run, hub) is not None:
        workflow.store.save(run)
    if run.pr is not None:
        run.state, run.due_at, run.backoff, run.blocker = WATCHING, workflow.clock(), 0, None
        workflow.store.save(run)
        return True
    if run.completion and run.completion.get("head") == run.branch["recorded_head"]:
        _open(workflow, run, hub)
        return True
    run.completion = None
    return False
