"""The only door a runner has.

A runner works on a repository's own code, so it is given nothing that could
publish: no GitHub token, no AWS credential, no way to the table. It has one
token, for one job, and this broker, which answers four things for that job:

- GET  /job       what to do;
- POST /artifact  where to put one file of proposed changes;
- POST /invoked   that the target command has actually been started;
- POST /result    a checkpoint, completion or blocker.

The token is the job's: signed with a secret the runner never sees, naming
the run and the job, and good until the job expires. A request with a token
for a job the run is no longer waiting on is refused, so a runner that was
replaced, or that outlived its job, can change nothing.

Results are handed to the coordinator, which checks what they propose and
publishes it. The answer to a result is the coordinator's acknowledgement,
and a runner starts its next piece of work only when it has one.
"""

import base64
import hashlib
import hmac
import json

from common.spec_implementation import MODE_REVIEW_CORRECTION, Blocked, jobs, review
from common.spec_implementation.github import Unavailable
from common.spec_implementation.state import RUN, Conflict, Run, Stale


PATHS = ("/job", "/artifact", "/invoked", "/result")


class Denied(Exception):
    """A request the broker will not serve: the HTTP status and one fixed word."""

    def __init__(self, status, reason):
        super().__init__(reason)
        self.status = status
        self.reason = reason


def _encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def token(secret, run, job):
    """Return the token a job's runner is started with."""
    claims = _encode(json.dumps({"pk": run.pk, "job": job["job_id"], "exp": job["expires_at"]},
                                sort_keys=True).encode("utf-8"))
    return f"{claims}.{hmac.new(secret, claims.encode('ascii'), hashlib.sha256).hexdigest()}"


class Broker:
    def __init__(self, workflow):
        self.workflow = workflow
        self.store = workflow.store
        self.artifacts = workflow.artifacts
        self.clock = workflow.clock

    # --- who is calling -------------------------------------------------------

    def authenticate(self, held):
        """Return (run, job) for a token, or raise Denied."""
        claims = None
        try:
            encoded, _, signature = (held or "").partition(".")
            expected = hmac.new(self.workflow.secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
            if encoded and hmac.compare_digest(expected, signature):
                claims = json.loads(_decode(encoded))
        except Exception:
            pass
        if not isinstance(claims, dict):
            raise Denied(401, "unauthorized")
        if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] <= self.clock():
            raise Denied(401, "expired")
        item = self.store.table.get(claims.get("pk"), RUN)
        run = Run.from_item(item) if item else None
        job = run.job if run else None
        if not job or job.get("job_id") != claims.get("job"):
            raise Denied(409, "wrong_job")
        if job.get("finished"):
            raise Denied(409, "finished")
        if job["expires_at"] <= self.clock():
            raise Denied(401, "expired")
        return run, job

    # --- the four requests ----------------------------------------------------

    def handle(self, method, path, held, body):
        """Answer one request. Return (HTTP status, a JSON answer)."""
        try:
            run, job = self.authenticate(held)
            if (method, path) == ("GET", "/job"):
                return 200, self._job(run, job)
            if method == "POST" and not isinstance(body, dict):
                raise Denied(400, "bad_request")
            if (method, path) == ("POST", "/artifact"):
                return 200, self._artifact(run, job, body)
            if (method, path) == ("POST", "/invoked"):
                return 200, self._invoked(run, job, body)
            if (method, path) == ("POST", "/result"):
                return self._result(run, job, body)
            raise Denied(404, "not_found")
        except Denied as denied:
            return denied.status, {"error": denied.reason}
        except jobs.Rejected as rejected:
            return 400, {"error": rejected.reason}
        except Conflict:
            return 423, {"error": "busy"}  # another worker has the run; ask again

    def _job(self, run, job):
        shown = jobs.public(job, expected_parent=(run.branch or {}).get("recorded_head"),
                            checkout_url=self.artifacts.url(job["checkout_key"], "GET", jobs.URL_SECONDS))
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
            raise Denied(409, "discarded")
        hub = self.workflow.hub(run.repository)
        try:
            asked, _ = review.verify(run, hub, record, self.clock())
            where = review.location(hub, record)
        except review.Discarded:
            raise Denied(409, "discarded") from None
        except Unavailable:
            raise Denied(503, "unavailable") from None
        return {"directive": asked, **({"location": where} if where else {})}

    def _artifact(self, run, job, body):
        name = body.get("name")
        if not isinstance(name, str) or not jobs.ARTIFACT_NAME.match(name):
            raise Denied(400, "bad_name")
        if job["artifacts"] >= jobs.MAX_ARTIFACTS:
            raise Denied(429, "too_many_artifacts")
        job["artifacts"] += 1
        self.store.save(run)
        key = f"jobs/{job['job_id']}/{name}"
        return {"key": key, "url": self.artifacts.url(key, "PUT", jobs.URL_SECONDS),
                "max_bytes": jobs.MAX_ARTIFACT_BYTES}

    def _invoked(self, run, job, body):
        if body.get("job_id") != job["job_id"]:
            raise Denied(409, "wrong_job")
        evidence = jobs.invocation(job, body.get("invocation"))
        if not job.get("invoked"):
            evidence["at"] = self.clock()
            job["invoked"] = evidence
            run.invocations.append(evidence)
            self.store.save(run)
            self.workflow.invoked(run, job)
        return {"recorded": True}

    def _result(self, run, job, body):
        try:
            self.store.accept(run, body)
        except Stale as stale:
            return 409, {"error": stale.reason}
        result = jobs.result(job, body)
        self.store.claim(run)  # Conflict: another worker is publishing for this run
        try:
            ack = self.workflow.result(run, job, result)
        except Blocked as blocked:
            return 409, {"error": "blocked", "blocker": blocked.as_dict()}
        except review.Discarded:
            return 409, {"error": "discarded"}  # the request it was for is no longer good: nothing is published
        finally:
            self.store.release(run)
        return 200, {"ack": ack}

    # --- a result's proposed changes ------------------------------------------

    def proposed(self, job, result):
        """Return the bytes a result's artifact names, checked against its digest, or raise Rejected."""
        held = result.get("artifact")
        if held is None:
            return None
        if not held["key"].startswith(f"jobs/{job['job_id']}/"):
            raise jobs.Rejected("foreign_artifact")
        data = self.artifacts.get(held["key"], jobs.MAX_ARTIFACT_BYTES)
        if data is None:
            raise jobs.Rejected("artifact_missing_or_too_large")
        if hashlib.sha256(data).hexdigest() != held["digest"]:
            raise jobs.Rejected("artifact_digest_mismatch")
        return data


class S3Artifacts:
    """Job artifacts in a bucket that expires them. Runners reach it only by the addresses given here."""

    def __init__(self, bucket, client=None):
        self.bucket = bucket
        self._client = client

    def client(self):
        if self._client is None:
            import boto3
            self._client = boto3.client("s3")
        return self._client

    def put(self, key, data):
        self.client().put_object(Bucket=self.bucket, Key=key, Body=data, ServerSideEncryption="AES256")

    def size(self, key):
        try:
            return self.client().head_object(Bucket=self.bucket, Key=key)["ContentLength"]
        except Exception:
            return None

    def get(self, key, limit):
        """Return an object's bytes, or None when it is missing or larger than `limit`."""
        size = self.size(key)
        if size is None or size > limit:
            return None
        return self.client().get_object(Bucket=self.bucket, Key=key)["Body"].read(limit + 1)[:limit]

    def url(self, key, method, seconds):
        operation = {"GET": "get_object", "PUT": "put_object"}[method]
        return self.client().generate_presigned_url(
            operation, Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=seconds)
