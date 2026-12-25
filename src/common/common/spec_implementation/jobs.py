"""What the coordinator asks of a runner, and what a runner may answer.

A job is one bounded piece of work for the runner: run the target
repository's own command, in one mode, on one pinned checkout, for one branch.
A result is what the runner reports back: that the command was started, a
group of finished tasks with the changes proposed for them, that everything is
done and validated, or what stopped it.

Both have a version, and both are checked here for their shape before
anything is done with them. A result is the word of a process that ran a
repository's own code, so nothing in it is believed for being there: its
numbers must be the job's, the command it says it ran must be the one command
there is, from the file that was pinned, and what it proposes is checked again
before any of it is published.

There is no credential in a job and no place for one in a result.
"""

import hashlib
import re
import uuid

from common.spec_implementation import (MODE_CI_CORRECTION, MODE_IMPLEMENTATION, MODE_REVIEW_CORRECTION,
                                        MODES, TARGET_SKILL)

VERSION = 1

CHECKPOINT = "checkpoint"
COMPLETE = "validated_complete"
BLOCKED = "blocked"
STATUSES = (CHECKPOINT, COMPLETE, BLOCKED)

JOB_SECONDS = 2 * 60 * 60
URL_SECONDS = 15 * 60
MAX_ARTIFACTS = 200
MAX_ARTIFACT_BYTES = 5 * 1024 * 1024
MAX_CHECKOUT_BYTES = 200 * 1024 * 1024

# Where the one command may be defined in a checkout. Nothing else is that command.
SKILL_PATHS = (".claude/skills/speckit-implement/SKILL.md", ".claude/commands/speckit-implement.md")

TASK_ID = re.compile(r"^T\d{3,5}$")
SHA = re.compile(r"^[0-9a-f]{40}$")
DIGEST = re.compile(r"^[0-9a-f]{64}$")
CODE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")
ARTIFACT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")


class Rejected(Exception):
    """A runner sent something that is not a valid part of its job. The reason is one fixed word."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def issue(run, mode, checkout_sha, skill, now, scope=None, seconds=JOB_SECONDS):
    """Return a new job for a run. `skill` is {"path", "digest"} of the command in the pinned checkout."""
    assert mode in MODES
    job_id = uuid.uuid4().hex
    return {
        "version": VERSION, "job_id": job_id, "run_id": run.run_id, "generation": run.generation,
        "lease_epoch": run.lease_epoch,
        "repository": run.repository, "repository_id": run.repository_id, "spec_dir": run.spec_dir,
        "branch": run.branch["name"], "command": TARGET_SKILL, "mode": mode,
        "checkout_sha": checkout_sha, "skill": dict(skill), "scope": dict(scope or {}),
        "planned_task_ids": list(run.planned_task_ids),
        "checkout_key": f"jobs/{job_id}/checkout.tar.gz",
        "issued_at": now, "expires_at": now + seconds,
        # what has happened to it
        "artifacts": 0, "invoked": None, "acks": [], "finished": False,
    }


def public(job, expected_parent, checkout_url=None):
    """Return a job as the attempt at it sees it."""
    shown = {name: job[name] for name in (
        "version", "job_id", "run_id", "generation", "lease_epoch", "repository", "spec_dir", "branch",
        "command", "mode", "checkout_sha", "scope", "planned_task_ids", "expires_at")}
    if checkout_url is not None:
        shown["checkout_url"] = checkout_url
    shown.update(expected_parent=expected_parent, max_artifact_bytes=MAX_ARTIFACT_BYTES,
                 invoked=bool(job.get("invoked")),
                 acks=[dict(ack) for ack in job.get("acks", [])])
    return shown


def proposal(text):
    """Return (the bytes of proposed changes, what is kept of them), or raise Rejected.

    Only their digest is kept. It is made here, from what was handed over.
    """
    if not isinstance(text, str):
        raise Rejected("bad_changes")
    if len(text) > MAX_ARTIFACT_BYTES:
        raise Rejected("too_large")
    try:
        data = text.encode("utf-8")
    except UnicodeEncodeError:
        raise Rejected("bad_changes") from None
    if len(data) > MAX_ARTIFACT_BYTES:
        raise Rejected("too_large")
    return data, {"digest": hashlib.sha256(data).hexdigest()}


def _code(value):
    return isinstance(value, str) and bool(CODE.match(value))


def invocation(job, claimed):
    """Return the evidence that the one command was started, or raise Rejected.

    The command must be the exact one, started, from a file that is that
    command in the checkout the job pinned.
    """
    if not isinstance(claimed, dict):
        raise Rejected("no_invocation")
    if claimed.get("command") != job["command"] or job["command"] != TARGET_SKILL:
        raise Rejected("wrong_command")
    if claimed.get("invoked") is not True:
        raise Rejected("not_invoked")
    skill = job["skill"]
    if claimed.get("skill_path") != skill["path"] or skill["path"] not in SKILL_PATHS:
        raise Rejected("wrong_skill")
    if claimed.get("skill_digest") != skill["digest"]:
        raise Rejected("wrong_skill_digest")
    return {"job_id": job["job_id"], "mode": job["mode"], "command": job["command"],
            "skill_path": skill["path"], "skill_digest": skill["digest"],
            "checkout_sha": job["checkout_sha"], "branch": job["branch"],
            "reference": job["scope"].get("reference")}


def result(job, body):
    """Return a runner's result with its shape checked, or raise Rejected.

    Whether its numbers are the job's is checked by the store; what it
    proposes is checked before publication. This is only about its form, and
    about what it says of the job it is for.
    """
    if not isinstance(body, dict) or body.get("version") != VERSION:
        raise Rejected("wrong_version")
    status = body.get("status")
    if status not in STATUSES:
        raise Rejected("wrong_status")
    task_ids = body.get("task_ids") or []
    if not isinstance(task_ids, list) or not all(isinstance(t, str) and TASK_ID.match(t) for t in task_ids) \
            or len(set(task_ids)) != len(task_ids):
        raise Rejected("bad_task_ids")
    reference = body.get("reference")
    if reference != job["scope"].get("reference"):
        raise Rejected("wrong_scope")  # work for another check or comment than the job was given
    if job["mode"] == MODE_IMPLEMENTATION and reference is not None:
        raise Rejected("wrong_scope")
    if job["mode"] in (MODE_CI_CORRECTION, MODE_REVIEW_CORRECTION) and reference is None:
        raise Rejected("wrong_scope")

    checked = {"version": VERSION, "status": status, "task_ids": list(task_ids), "reference": reference,
               "job_id": body.get("job_id"), "run_id": body.get("run_id"),
               "generation": body.get("generation"), "lease_epoch": body.get("lease_epoch"),
               "expected_parent": None, "validation": None, "blocker": None, "artifact": None, "proposal": None}

    if status == BLOCKED:
        blocker = body.get("blocker")
        if not isinstance(blocker, dict) or not _code(blocker.get("step")) or not _code(blocker.get("reason")):
            raise Rejected("bad_blocker")
        checked["blocker"] = {"step": blocker["step"], "reason": blocker["reason"]}
        # A blocker met before the command could start has no invocation to show.
        if body.get("invocation") is not None:
            invocation(job, body["invocation"])
        return checked

    # Anything but a blocker claims work by the command, so the command must have been started.
    invocation(job, body.get("invocation"))
    if not job.get("invoked"):
        raise Rejected("not_invoked")
    parent = body.get("expected_parent")
    if not isinstance(parent, str) or not SHA.match(parent):
        raise Rejected("bad_parent")
    checked["expected_parent"] = parent
    validation = body.get("validation")
    if not isinstance(validation, dict) or type(validation.get("passed")) is not bool:
        raise Rejected("no_validation")
    checked["validation"] = {"passed": validation["passed"]}
    if body.get("changes") is not None:
        checked["proposal"], checked["artifact"] = proposal(body["changes"])
    held = body.get("artifact")
    if held is not None:
        if not isinstance(held, dict) or not isinstance(held.get("key"), str) \
                or not isinstance(held.get("digest"), str) or not DIGEST.match(held["digest"]):
            raise Rejected("bad_artifact")
        if not held["key"].startswith(f"jobs/{job['job_id']}/"):
            raise Rejected("foreign_artifact")
        checked["artifact"] = {"key": held["key"], "digest": held["digest"]}
    if status == CHECKPOINT and checked["artifact"] is None:
        raise Rejected("no_artifact")
    return checked
