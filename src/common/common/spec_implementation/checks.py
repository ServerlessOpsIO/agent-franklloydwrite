"""What the pull request's required checks say about its head, as GitHub has it now.

Whether a pull request is ready for review depends on the checks its base
branch requires, and on nothing else that happens to run. So two things are
read, every time, and nothing is remembered from an earlier look:

- which checks are required: from the rules that apply to the base branch and
  from the branch's own protection, both. A required check may name the app
  that must report it; a result under the same name from anyone else is then
  not that check;
- what was reported for the head commit: check runs and commit statuses.

A required check nobody has reported on the head may have been reported on
GitHub's test merge of the pull request instead. That result counts only when
the test merge is of this very head.

Each required check comes out as passed, pending or failed, and the whole as
one of:

- `pass`: every required check passed;
- `pending`: none failed and at least one has not reported or not finished.
  Pending is never passed;
- `fail`: at least one failed;
- `none`: it was read that no check is required.

When what is required, or what was reported, cannot be read, that is neither
`none` nor `pass`: it is `Unobservable`, and the caller says so. A read that
failed for a moment (GitHub down, a rate limit) is `Unavailable` as everywhere
else, and is simply tried again later.

A check that is not required and failed is listed (`optional_failures`), to be
reported. It is never in the way and never corrected.

The snapshot is the data model's `CheckSnapshot`: `required_contexts`,
`source_ids`, `outcomes` and `observed_at`, with the head it is of, and
`test_merge_sha` (`ImplementationPR.test_merge_sha`) when a result was taken
from the test merge. It holds names, IDs and outcomes, and no output of any
check.
"""

from common.spec_implementation.github import Denied, Unavailable

PASS = "pass"
PENDING = "pending"
FAIL = "fail"
NONE = "none"

# A check run that ended in one of these did what was required of it.
PASSING = ("success", "neutral", "skipped")
ANY_SOURCE = -1
# A read that was not denied and failed for one of these reasons will fail the same way next time too.
LASTING = ("forbidden", "incomplete", "unreadable")
BASE = "main"


class Unobservable(Exception):
    """The required checks, or their results, cannot be read. The reason is one fixed word."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _read(read, *arguments):
    try:
        return read(*arguments)
    except Unavailable as unavailable:
        if isinstance(unavailable, Denied) or unavailable.reason in LASTING:
            raise Unobservable(unavailable.reason) from None
        raise


# --- what is required -----------------------------------------------------------


def _source(value):
    """Return the app a required check must come from, or None when any source will do."""
    if isinstance(value, bool) or not isinstance(value, int) or value == ANY_SOURCE:
        return None
    return value


def _require(found, context, source):
    if not isinstance(context, str) or not context:
        raise Unobservable("incomplete")
    sources = found.setdefault(context, [])
    if source not in sources:
        sources.append(source)


def required(hub, base=BASE):
    """Return {check name: [the app it must come from, or None for any]} for a base branch.

    Raises Unobservable when either place a requirement can be written in
    cannot be read, or is not of the form GitHub documents: a requirement
    that was not seen would otherwise be taken for none.
    """
    found = {}
    for rule in _read(hub.rules, base):
        if not isinstance(rule, dict):
            raise Unobservable("incomplete")
        if rule.get("type") != "required_status_checks":
            continue
        wanted = (rule.get("parameters") or {}).get("required_status_checks")
        if not isinstance(wanted, list):
            raise Unobservable("incomplete")
        for check in wanted:
            if not isinstance(check, dict):
                raise Unobservable("incomplete")
            _require(found, check.get("context"), _source(check.get("integration_id")))

    branch = _read(hub.branch, base)
    if not isinstance(branch, dict):
        raise Unobservable("not_visible")
    protection = branch.get("protection")
    if branch.get("protected") and not isinstance(protection, dict):
        raise Unobservable("incomplete")  # protected, and how is not shown
    status = (protection or {}).get("required_status_checks")
    if (protection or {}).get("enabled") and status is not None:
        if not isinstance(status, dict):
            raise Unobservable("incomplete")
        if status.get("enforcement_level") != "off":
            checks = status.get("checks") or []
            contexts = status.get("contexts") or []
            if not isinstance(checks, list) or not isinstance(contexts, list):
                raise Unobservable("incomplete")
            for check in checks:
                if not isinstance(check, dict):
                    raise Unobservable("incomplete")
                _require(found, check.get("context"), _source(check.get("app_id")))
            for context in contexts:
                if context not in found:
                    _require(found, context, None)
    return found


# --- what was reported ------------------------------------------------------------


def _number(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else -1


def reported(hub, sha):
    """Return (latest check run by (name, app), latest status by context) for a commit."""
    runs, statuses = {}, {}
    for run in _read(hub.check_runs, sha):
        if not isinstance(run, dict) or not isinstance(run.get("name"), str):
            raise Unobservable("incomplete")
        key = (run["name"], (run.get("app") or {}).get("id"))
        if key not in runs or _number(run.get("id")) > _number(runs[key].get("id")):
            runs[key] = run
    for status in _read(hub.statuses, sha):
        if not isinstance(status, dict) or not isinstance(status.get("context"), str):
            raise Unobservable("incomplete")
        held = statuses.get(status["context"])
        if held is None or _number(status.get("id")) > _number(held.get("id")):
            statuses[status["context"]] = status
    return runs, statuses


def _of_run(run):
    if run.get("status") != "completed":
        return PENDING
    return PASS if run.get("conclusion") in PASSING else FAIL


def _of_status(status):
    state = status.get("state")
    return PASS if state == "success" else PENDING if state == "pending" else FAIL


def _worst(outcomes):
    return FAIL if FAIL in outcomes else PENDING if PENDING in outcomes else PASS


def judge(context, source, seen):
    """Return a required check's outcome from what was reported, or None when nothing was.

    With a source, only that app's check run is the check. Without one, a
    check run from any app and a status both are, and all of them must pass.
    """
    runs, statuses = seen
    found = [_of_run(run) for (name, app), run in runs.items()
             if name == context and (source is None or app == source)]
    if source is None and context in statuses:
        found.append(_of_status(statuses[context]))
    return _worst(found) if found else None


def _merge_of(hub, merge_sha, head):
    """Say whether a commit is GitHub's test merge of this head: a merge, with the head as a parent."""
    if not isinstance(merge_sha, str) or not merge_sha or merge_sha == head:
        return False
    commit = _read(hub.commit, merge_sha)
    parents = [(parent or {}).get("sha") for parent in (commit or {}).get("parents") or []]
    return len(parents) == 2 and head in parents


# --- the snapshot -----------------------------------------------------------------


def observe(hub, pull, head, now):
    """Return the snapshot of a pull request's required checks at its head.

    `pull` is the pull request as GitHub has it now. Raises Unobservable, or
    Unavailable when GitHub could not be asked just now.
    """
    wanted = required(hub, ((pull.get("base") or {}).get("ref")) or BASE)
    seen = reported(hub, head)
    judged = {(context, source): judge(context, source, seen)
              for context, sources in wanted.items() for source in sources}

    merge_sha = None
    if any(outcome is None for outcome in judged.values()):
        candidate = pull.get("merge_commit_sha")
        if _merge_of(hub, candidate, head):
            on_merge = reported(hub, candidate)
            for (context, source), outcome in list(judged.items()):
                if outcome is None:
                    judged[(context, source)] = judge(context, source, on_merge)
                    if judged[(context, source)] is not None:
                        merge_sha = candidate

    outcomes = {context: _worst([judged[(context, source)] or PENDING for source in sources])
                for context, sources in wanted.items()}
    source_ids = {}
    for context, sources in wanted.items():
        named = sorted(source for source in sources if source is not None)
        if named:
            source_ids[context] = named[0] if len(named) == 1 else named

    runs, statuses = seen
    failed = {name for (name, _), run in runs.items() if _of_run(run) == FAIL}
    failed |= {context for context, status in statuses.items() if _of_status(status) == FAIL}
    return {
        "head": head,
        "required_contexts": sorted(wanted),
        "source_ids": source_ids,
        "outcomes": outcomes,
        "optional_failures": sorted(failed - set(wanted)),
        "observed_at": now,
        "test_merge_sha": merge_sha,
        "state": NONE if not wanted else _worst(list(outcomes.values())),
    }


def failing(snapshot):
    """Return the required checks a snapshot shows as failed, by name, in order."""
    return [context for context in snapshot["required_contexts"] if snapshot["outcomes"].get(context) == FAIL]


def satisfied(snapshot):
    """Say whether a snapshot allows readiness: every required check passed, or none is required."""
    return snapshot["state"] in (PASS, NONE)
