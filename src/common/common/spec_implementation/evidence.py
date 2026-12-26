"""Whether the Plan phase is finished: two checks, each made whatever the other says.

1. The related issue links a pull request that was actually merged, in this
   repository, from this repository's branch `plan/<spec name>`.
2. `tasks.md` is in the spec's directory on `main`, at the commit that was
   pinned when the target was resolved.

Each check ends as pass, fail or unavailable, with a reason. Unavailable
means GitHub could not be read: it is not a failure and it is not a pass, and
only two passes make a verified Plan.

What the app may not read is none of the three. A requester can wave through
a Plan that is unfinished, and not access that is denied, so then there is no
evidence at all (Denied). GitHub conceals by saying that a thing is not
there, so that a pull request or tasks.md is missing is believed only while
the repository itself is still to be seen.

A link from the issue is where to look, not proof: the pull request it names
is read, and its merge, its branch and its repository are what count. A
branch with the right name proves nothing by itself.

The task IDs in tasks.md, in order, are kept as the baseline that finished
work is later checked against. With no tasks.md there is no baseline; if the
requester goes on regardless, it is the target command that says whether it
can work without one.
"""

import hashlib
import json
import re

from common.spec_implementation.github import Denied, Unavailable
from common.spec_implementation.resolve import MAIN

PASS = "pass"
FAIL = "fail"
UNAVAILABLE = "unavailable"

MERGE = "merged_plan_pull"
TASKS = "tasks_on_main"

TASK_LINE = re.compile(r"^\s*[-*]\s+\[[ xX]\]\s+(T\d{3,5})\b", re.MULTILINE)

# How far a linked pull request got before it failed, and the reason each failure has.
_STEPS = ("not_merged", "wrong_repository", "wrong_head", "wrong_base")


def baseline(text):
    """Return the task IDs of a tasks.md, in order, each once."""
    seen = []
    for found in TASK_LINE.finditer(text or ""):
        if found.group(1) not in seen:
            seen.append(found.group(1))
    return seen


def _failed_at(pull, target):
    """Return which step a pull request fails as the Plan's, or None when it is the Plan's."""
    repository = target.spec.repository_id
    head, base = pull.get("head") or {}, pull.get("base") or {}
    if not pull.get("merged"):
        return "not_merged"
    if (head.get("repo") or {}).get("id") != repository or (base.get("repo") or {}).get("id") != repository:
        return "wrong_repository"
    if head.get("ref") != f"plan/{target.spec.basename}":
        return "wrong_head"
    if base.get("ref") != MAIN:
        return "wrong_base"
    return None


def _merge(hub, target):
    """Return (result, reason, the pull request that proves it or None)."""
    unreadable, furthest = False, None
    for number in target.issue.linked_pr_ids:
        try:
            pull = hub.settled(hub.pull(number))
        except Denied:
            raise
        except Unavailable:
            unreadable = True
            continue
        if pull is None:
            continue
        failed = _failed_at(pull, target)
        if failed is None:
            return PASS, None, pull
        if furthest is None or _STEPS.index(failed) > _STEPS.index(furthest):
            furthest = failed
    if unreadable:
        return UNAVAILABLE, "unreadable", None  # one that could not be read might have been the one
    return FAIL, furthest or "no_linked_pull", None


def _tasks(hub, target, path):
    try:
        text = hub.settled(hub.file(path, target.spec.main_sha))
    except Denied:
        raise
    except Unavailable:
        return UNAVAILABLE, "unreadable", []
    if text is None:
        return FAIL, "tasks_missing", []
    return PASS, None, baseline(text)


def probe(hub, target, now):
    """Return the Plan evidence for a resolved target. Both checks are always made. Raises Denied without access."""
    merge, merge_reason, pull = _merge(hub, target)
    path = f"{target.spec.spec_dir}/tasks.md"
    tasks, tasks_reason, planned = _tasks(hub, target, path)
    target.spec.task_file_evidence = tasks
    target.spec.planned_task_ids = planned
    shown = [merge, merge_reason, pull["id"] if pull else None, tasks, tasks_reason]
    return {
        "merge_result": merge, "tasks_result": tasks,
        "reason_codes": {"merge": merge_reason, "tasks": tasks_reason},
        "pr_id": pull["id"] if pull else None,
        "merge_metadata": {"number": pull["number"], "merged_at": pull.get("merged_at"),
                           "merge_commit_sha": pull.get("merge_commit_sha")} if pull else None,
        "head_ref": pull["head"]["ref"] if pull else None,
        "main_sha": target.spec.main_sha, "tasks_path": path, "observed_at": now,
        "planned_task_ids": planned,
        # Names what a requester was shown. A consent is for one of these and no other.
        "warning_revision": hashlib.sha256(json.dumps(shown).encode("utf-8")).hexdigest()[:16],
    }


def verified(evidence):
    return bool(evidence) and evidence["merge_result"] == PASS and evidence["tasks_result"] == PASS


def failures(evidence):
    """Return each check that did not pass, with its result and reason, in a fixed order."""
    return [{"check": check, "result": evidence[f"{name}_result"], "reason": evidence["reason_codes"][name]}
            for check, name in ((MERGE, "merge"), (TASKS, "tasks")) if evidence[f"{name}_result"] != PASS]
