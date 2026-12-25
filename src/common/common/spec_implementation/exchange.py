"""All that an attempt may ask of the coordinator.

An attempt runs a repository's own code, so it is given nothing that could
publish: no GitHub token, no AWS credential, no way to the table. The trusted
part of the agent holds the other end of its one channel and passes on what it
asks to the exchange made for that attempt, which answers three things:

- `job`      what to do;
- `invoked`  that the target command has actually been started;
- `result`   a checkpoint, completion or blocker.

An exchange is for one job. Which job that is was settled when the attempt was
started and is not taken from what it says. When the run is no longer waiting
on that job, because it ended, ran out of time, or was taken over, every
further question is refused, so an attempt that was replaced can change
nothing.

What an attempt proposes comes with the result, as text. It is measured and
its digest is made here, handed to the coordinator, which checks all of it and
publishes it, and kept nowhere. The answer to a result is the coordinator's
acknowledgement, and an attempt starts its next piece of work only when it has
one.

An answer is a dictionary. One with `error` is a refusal, as one fixed word;
`busy` and `unavailable` mean that it may be asked again.
"""

from common.spec_implementation import MODE_REVIEW_CORRECTION, Blocked, jobs, review
from common.spec_implementation.github import Unavailable
from common.spec_implementation.state import Conflict, Stale

BUSY = "busy"
UNAVAILABLE = "unavailable"
AGAIN = (BUSY, UNAVAILABLE)


class Refused(Exception):
    """Something the exchange will not answer. The reason is one fixed word."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class Exchange:
    """The coordinator's end of one attempt's channel."""

    def __init__(self, workflow, repository_id, spec_dir, job_id):
        self.workflow = workflow
        self.store = workflow.store
        self.target, self.job_id = (repository_id, spec_dir), job_id

    def held(self):
        """Return (run, job) as they are now. Raises Refused when the run no longer waits on this job."""
        run = self.store.load(*self.target)
        job = run.job if run else None
        if not job or job.get("job_id") != self.job_id:
            raise Refused("wrong_job")
        if job.get("finished"):
            raise Refused("finished")
        if job["expires_at"] <= self.workflow.clock():
            raise Refused("expired")
        return run, job

    def ask(self, what, body=None):
        """Answer one question."""
        try:
            run, job = self.held()
            if what == "job":
                return {"job": self._job(run, job)}
            if not isinstance(body, dict):
                raise Refused("bad_request")
            if what == "invoked":
                return self._invoked(run, job, body)
            if what == "result":
                return self._result(run, job, body)
            raise Refused("not_found")
        except (Refused, jobs.Rejected, Stale) as refused:
            return {"error": refused.reason}
        except Conflict:
            return {"error": BUSY}  # another worker has the run

    def _job(self, run, job):
        shown = jobs.public(job, expected_parent=(run.branch or {}).get("recorded_head"))
        if job["mode"] == MODE_REVIEW_CORRECTION:
            shown["scope"] = dict(shown["scope"], **self._request(run, job))
        return shown

    def _request(self, run, job):
        """Return what a review request asks, read from GitHub now and kept nowhere.

        The comment and its author's right are confirmed before the text is
        handed on. This only reads: a request that is no longer good is
        dropped by whoever holds the run.
        """
        record = review.of_job(run, job)
        if record is None or record.get("job_id") != job["job_id"]:
            raise Refused("discarded")
        try:
            hub = self.workflow.recorded(run)
            asked, _ = review.verify(run, hub, record, self.workflow.clock())
            where = review.location(hub, record)
        except (review.Discarded, Blocked):
            raise Refused("discarded") from None  # whoever holds the run next finds the same, and says so
        except Unavailable:
            raise Refused(UNAVAILABLE) from None
        return {"directive": asked, **({"location": where} if where else {})}

    def _invoked(self, run, job, body):
        evidence = jobs.invocation(job, body.get("invocation"))
        if not job.get("invoked"):
            evidence["at"] = self.workflow.clock()
            job["invoked"] = evidence
            run.invocations.append(evidence)
            self.store.save(run)
            self.workflow.invoked(run, job)
        return {"recorded": True}

    def _result(self, run, job, body):
        self.store.accept(run, body)
        result = jobs.result(job, body)
        self.store.claim(run)  # Conflict: another worker has the run
        try:
            return {"ack": self.workflow.result(run, job, result)}
        except Blocked as blocked:
            return {"error": "blocked", "blocker": blocked.as_dict()}
        except review.Discarded:
            return {"error": "discarded"}  # the request it was for is no longer good: nothing is published
        finally:
            self.store.release(run)
