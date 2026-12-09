"""From the command's work to an open pull request: taking results, in order, and opening review.

A runner reports one unit of work at a time and holds the command until the
unit is acknowledged. For each result, while the run is held:

1. A result that was already published is acknowledged again, as it was. A
   publication that was cut short is finished first.
2. The result is checked (`checkpoints`), and what passes is published as one
   commit (`publisher`). The acknowledgement names that commit, which is what
   the runner builds its next unit on. So the units are published in the
   order they were made, each confirmed before the next exists.
3. When the command says it is done, and every planned task is marked done
   at the head that was published, the run holds its completion and the pull
   request is opened (`pull_requests`), with the issue told.

How a result can end:

- acknowledged: published, and the runner may go on;
- not yet (`None`): GitHub could not be read or reached before anything a
  person could see was made; the runner asks again, and nothing is repeated;
- stopped: the run is blocked, with the step and the reason, and what was
  confirmed until then stays as it is. A failed push leaves no pull request;
  a pull request that cannot be opened leaves no milestone.

An open pull request is the end of delivery and not of the work: the run goes
on to have its checks followed, and nothing here calls it complete.
"""

from common.spec_implementation import MODE_IMPLEMENTATION, WATCHING, Blocked, jobs
from common.spec_implementation import checkpoints, publisher, pull_requests
from common.spec_implementation.github import Unavailable

WATCH_SECONDS = 5 * 60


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
        job["finished"] = True
        workflow.store.save(run)
        if workflow.corrected is not None:
            workflow.corrected(run, hub)
        return
    if not run.completion or run.completion.get("head") != head:
        # Read from what was published, not from what the runner said of it.
        checkpoints.finished(run, hub.file(checkpoints.tasks_path(run), head))
        run.completion = {"job_id": job["job_id"], "head": head, "validated_at": now, "commits": len(run.commits)}
    job["finished"] = True
    run.due_at, run.backoff = now, 0
    workflow.store.save(run)
    try:
        pull_requests.open_pull(workflow, run, hub)
    except Unavailable:
        _reload(workflow, run)  # all of it is pushed; the scheduled function opens the pull request


def result(workflow, run, job, result):
    """Take a runner's result for a held run. Return its acknowledgement, or None for "ask again".

    Raises Blocked, having stopped the run, when the result cannot be
    published or review cannot be opened.
    """
    if result["status"] == jobs.BLOCKED:
        blocker = result["blocker"]
        # A blocker met after the command was started is the command's own; before, the runner's.
        workflow.stop(run, Blocked(blocker["step"], blocker["reason"]),
                      source="skill" if job.get("invoked") else "runner")
        return {"job_id": job["job_id"], "blocked": True}

    hub = workflow.hub(run.repository)
    try:
        ack = checkpoints.duplicate(job, result)
        if ack is None and run.publishing:
            _acknowledge(workflow, run, publisher.settle(workflow, run, hub))
            ack = checkpoints.duplicate(run.job, result)
        if ack is None:
            before = hub.file(checkpoints.tasks_path(run), run.branch["recorded_head"])
            unit = checkpoints.accept(run, run.job, result, workflow.broker.proposed(run.job, result), before,
                                      workflow.protected)
            if unit.mode != MODE_IMPLEMENTATION:
                # A correction is published only for a check or comment that is authorized, and still is now.
                if workflow.authorize is None:
                    raise Blocked(checkpoints.CORRECTION, "not_authorized")
                workflow.authorize(run, unit, hub)
            if unit.changes:
                ack = _acknowledge(workflow, run, publisher.publish(workflow, run, hub, unit, run.job))
            else:
                ack = _nothing_to_publish(workflow, run, unit)
        if result["status"] == jobs.COMPLETE:
            _complete(workflow, run, hub)
        return ack
    except Unavailable:
        _reload(workflow, run)
        return None
    except Blocked as blocked:
        workflow.stop(run, blocked)
        raise


# --- what the scheduled function does with a run ------------------------------------


def follow(workflow, run):
    """Look at a run that is implementing. The caller holds the run.

    One whose work is all pushed and whose pull request is not open yet gets
    its pull request. Any other is waiting on its runner.
    """
    from common.spec_implementation import start
    if run.completion and run.pr is None:
        pull_requests.open_pull(workflow, run, workflow.hub(run.repository))
        return
    start.overdue(workflow, run)


def tracked(workflow, run):
    """Look at a run whose pull request is open. The caller holds the run.

    A milestone that could not be recorded on the issue is tried again, after
    looking for it there.
    """
    pull_requests.retry_unreported(workflow, run, workflow.hub(run.repository))
    run.due_at = workflow.clock() + WATCH_SECONDS
    workflow.store.save(run)


def resume(workflow, run, hub):
    """Take up what a stopped run had begun to deliver. Return whether no runner is needed any more.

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
        pull_requests.open_pull(workflow, run, hub)
        return True
    run.completion = None
    return False
