"""Taking an attempt's result as a unit of work that may be published.

An attempt ran a repository's own code, so what it reports is a claim. Before
any of it is published, the claim is checked here against what the
coordinator itself knows:

- the result is for the job the run is waiting on, and the command had been
  started when the work was done;
- the command's own validation passed;
- the proposed changes are of the agreed form, and every path is one the
  workflow may write: inside the repository, not under `.git`, not a workflow
  file, and not a path this deployment protects. One path that is not allowed
  refuses the whole unit;
- the unit was built on the commit the run's branch is at;
- the tasks it says it finished are the tasks its changes mark as done in the
  spec's `tasks.md`, no more and no fewer, and the task IDs in that file are
  still the ones that were planned. A task that was done stays done;
- completion is completion only when every planned task is marked done;
- a correction, which is work for a failing check or a review comment and
  not for a task, names the one check or comment its job was issued for.

What passes is a `Unit`: the bytes to write, the tasks they are for, and the
commit they follow. The record of the commit made from it (`commit`) holds the
data model's `TaskCommit.task_ids`, `expected_parent`, `artifact_digest` and
`correction_reference`; the publisher adds the rest.

Nothing here reads or writes GitHub, and nothing here keeps a path or a
file's content: a refusal is a step and one fixed word.
"""

import base64
import binascii
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from common.spec_implementation import MODE_IMPLEMENTATION, Blocked, jobs
from common.spec_implementation import evidence as evidences

VERSION = 1
MAX_FILES = 500
MAX_PATH_CHARS = 1024

STEP = "checkpoint"
VALIDATE = "validate"
CORRECTION = "correction"

WORKFLOWS = ".github/workflows"
REFERENCES = ("check", "comment")

DONE_LINE = re.compile(r"^\s*[-*]\s+\[[xX]\]\s+(T\d{3,5})\b", re.MULTILINE)


@dataclass
class Unit:
    """One accepted piece of work: what to write, what it is for, and what it follows."""

    status: str
    mode: str
    task_ids: List[str]                      # the tasks the commit is for
    claimed: List[str]                       # the tasks the result named
    changes: Dict[str, Optional[bytes]]      # path -> bytes, or None to remove the file
    digest: Optional[str]
    expected_parent: str
    reference: Optional[Dict[str, Any]] = None
    follow_up: bool = False                  # changes after the last task, attributed to its group
    done: List[str] = field(default_factory=list)  # every task marked done once the unit is applied


# --- the proposed changes -------------------------------------------------------


def refused(path, protected=()):
    """Return why a path may not be written, as one fixed word, or None when it may."""
    if not isinstance(path, str) or not path or len(path) > MAX_PATH_CHARS:
        return "forbidden_path"
    if path.startswith("/") or "\\" in path or any(ord(letter) < 32 or ord(letter) == 127 for letter in path):
        return "forbidden_path"
    parts = path.split("/")
    if any(part in ("", ".", "..") or part.lower() == ".git" for part in parts):
        return "forbidden_path"
    lowered = path.lower()
    if lowered == WORKFLOWS or lowered.startswith(WORKFLOWS + "/"):
        return "workflow_file"
    for held in protected:
        held = held.strip().rstrip("/")
        if held and (path == held or path.startswith(held + "/")):
            return "protected_path"
    return None


def read(data):
    """Return {path: bytes, or None to remove} from an attempt's artifact. Raises Blocked.

    The form is `{"version": 1, "changes": [{"path", "content": <base64>} | {"path", "delete": true}]}`,
    with nothing else in an entry and no path twice.
    """
    bad = Blocked(STEP, "bad_artifact")
    try:
        held = json.loads(data)
    except (ValueError, TypeError):
        raise bad from None
    if not isinstance(held, dict) or held.get("version") != VERSION or not isinstance(held.get("changes"), list):
        raise bad
    if len(held["changes"]) > MAX_FILES:
        raise Blocked(STEP, "too_many_files")
    found = {}
    for entry in held["changes"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or entry["path"] in found:
            raise bad
        if set(entry) == {"path", "delete"} and entry["delete"] is True:
            found[entry["path"]] = None
        elif set(entry) == {"path", "content"} and isinstance(entry["content"], str):
            try:
                found[entry["path"]] = base64.b64decode(entry["content"], validate=True)
            except (binascii.Error, ValueError):
                raise bad from None
        else:
            raise bad
    return found


# --- the tasks ------------------------------------------------------------------


def tasks_path(run):
    return f"{run.spec_dir}/tasks.md"


def done(text):
    """Return the task IDs a tasks.md marks as done, in order, each once."""
    seen = []
    for found in DONE_LINE.finditer(text or ""):
        if found.group(1) not in seen:
            seen.append(found.group(1))
    return seen


def _tasks_after(run, changes, before):
    """Return the tasks file as the unit leaves it, or raise Blocked when it is not the plan's any more."""
    path = tasks_path(run)
    if path not in changes:
        return before
    after = None
    try:
        after = changes[path].decode("utf-8") if changes[path] is not None else None
    except UnicodeDecodeError:
        pass
    if after is None:
        raise Blocked(STEP, "task_ids_changed")
    return after


def _evidence(run, changes, before):
    """Return (tasks newly marked done by the unit, every task then done). Raises Blocked.

    The file's task IDs must be the planned ones, and no task that was done
    may be open again.
    """
    after = _tasks_after(run, changes, before)
    if evidences.baseline(after) != list(run.planned_task_ids):
        raise Blocked(STEP, "task_ids_changed")
    was, now = done(before), done(after)
    if any(task not in now for task in was):
        raise Blocked(STEP, "task_unmarked")
    return [task for task in now if task not in was], now


def finished(run, tasks_text):
    """Check that the published tasks file shows every planned task done. Raises Blocked."""
    planned = list(run.planned_task_ids)
    if not planned:
        raise Blocked(STEP, "no_task_baseline")
    if tasks_text is None or evidences.baseline(tasks_text) != planned:
        raise Blocked(STEP, "task_ids_changed")
    marked = done(tasks_text)
    if any(task not in marked for task in planned):
        raise Blocked(VALIDATE, "tasks_unfinished")


# --- acceptance -----------------------------------------------------------------


def _reference(job, result):
    """Return the one check or comment a correction is for. Raises Blocked."""
    reference = (job.get("scope") or {}).get("reference")
    if not isinstance(reference, dict) or len(reference) != 1 or result.get("reference") != reference:
        raise Blocked(CORRECTION, "bad_reference")
    (kind, value), = reference.items()
    if kind not in REFERENCES or isinstance(value, bool) or not isinstance(value, (str, int)) or value in ("", 0):
        raise Blocked(CORRECTION, "bad_reference")
    return dict(reference)


def accept(run, job, result, data, tasks_before, protected=()):
    """Return the Unit a checked result proposes. Raises Blocked when it may not be published.

    `result` has passed `jobs.result`. `data` is the artifact's bytes, read
    against its digest, or None when the result has none. `tasks_before` is
    the spec's tasks.md at the commit the run's branch is at, or None when
    there is none.
    """
    for name, held in (("run_id", run.run_id), ("generation", run.generation), ("job_id", job["job_id"]),
                       ("lease_epoch", job["lease_epoch"])):
        if result.get(name) != held:
            raise Blocked(STEP, "stale_result")
    if not job.get("invoked"):
        raise Blocked("invoke", "not_invoked")
    if not (result.get("validation") or {}).get("passed"):
        raise Blocked(VALIDATE, "validation_failed")

    changes = read(data) if data is not None else {}
    for path in changes:
        why = refused(path, protected)
        if why:
            raise Blocked(STEP, why)
    status, mode = result["status"], job["mode"]
    if status == jobs.CHECKPOINT and not changes:
        raise Blocked(STEP, "no_changes")
    if result["expected_parent"] != (run.branch or {}).get("recorded_head"):
        raise Blocked(STEP, "stale_parent")

    claimed = list(result["task_ids"])
    unit = Unit(status=status, mode=mode, task_ids=list(claimed), claimed=claimed, changes=changes,
                digest=(result.get("artifact") or {}).get("digest"), expected_parent=result["expected_parent"])

    if mode != MODE_IMPLEMENTATION:
        # A correction is one unit, for one check or comment, and for no task.
        unit.reference = _reference(job, result)
        if claimed:
            raise Blocked(CORRECTION, "tasks_claimed")
        if status != jobs.COMPLETE or not changes:
            raise Blocked(CORRECTION, "no_changes")
        if tasks_path(run) in changes:
            newly, unit.done = _evidence(run, changes, tasks_before)
            if newly:
                raise Blocked(CORRECTION, "tasks_claimed")
        return unit

    if not run.planned_task_ids:
        raise Blocked(STEP, "no_task_baseline")
    if tasks_before is None:
        raise Blocked(STEP, "tasks_missing")
    newly, unit.done = _evidence(run, changes, tasks_before)
    if set(newly) != set(claimed):
        raise Blocked(STEP, "task_evidence_mismatch")
    unit.task_ids = newly  # in the plan's order
    if status == jobs.COMPLETE:
        if any(task not in unit.done for task in run.planned_task_ids):
            raise Blocked(VALIDATE, "tasks_unfinished")
        if changes and not newly:
            # Work after the last task belongs with that task's group.
            last = next((held for held in reversed(run.commits) if held.get("task_ids")), None)
            if last is None:
                raise Blocked(STEP, "no_task_attribution")
            unit.task_ids, unit.follow_up = list(last["task_ids"]), True
    return unit


def commit(unit, job):
    """Return what a unit contributes to the record of its commit (`TaskCommit`)."""
    return {"task_ids": list(unit.task_ids), "expected_parent": unit.expected_parent,
            "artifact_digest": unit.digest, "correction_reference": unit.reference,
            "mode": unit.mode, "job_id": job["job_id"], "follow_up": unit.follow_up,
            "status": unit.status, "claimed": list(unit.claimed)}


# --- acknowledgements -----------------------------------------------------------


def acknowledgement(job, record):
    """Return what an attempt is told of a published unit: the commit to build on, and the tasks it holds."""
    return {"job_id": job["job_id"], "order": record["order"], "sha": record["created_sha"],
            "parent": record["expected_parent"], "task_ids": list(record["task_ids"]),
            "status": record["status"], "digest": record["artifact_digest"], "claimed": list(record["claimed"])}


def duplicate(job, result):
    """Return the acknowledgement already given for this same result, or None.

    The same unit is the same changes, for the same tasks, on the same parent.
    """
    wanted = (result.get("expected_parent"), (result.get("artifact") or {}).get("digest"),
              result.get("status"), list(result.get("task_ids") or []))
    for held in job.get("acks") or []:
        if (held.get("parent"), held.get("digest"), held.get("status"), held.get("claimed")) == wanted:
            return dict(held)
    return None
