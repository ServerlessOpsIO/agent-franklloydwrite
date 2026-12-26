"""The implementation branch: its name, what already exists under it, and making it once.

The branch is named after the issue's type and the spec:
`<normalized issue type>/<spec basename>`, for example `feature/checkout-flow`.

Before anything is started, GitHub is asked what already exists under that
name: the branch itself and open pull requests from it. What is found is one
of four things:

- nothing: the work can start from `main`;
- the run's own, as it left it: the work can go on, once the requester has
  said to resume it;
- the run's own, but moved by someone else since: stop;
- not the run's at all: stop. Permission to resume cannot make it the run's.

A branch is the run's own only if the run made it, which its record or its
journal shows. A like-named branch that somebody else made is never written
to, whatever it holds.

The branch is made through the journal, at the commit of `main` the run
pinned, and only by a worker that holds the run.
"""

import hashlib
import json

from common.spec_implementation import Blocked
from common.spec_implementation.github import required

ACTION = "branch"   # the journal's name for making the branch
STEP = "branch"
REF = "ref"         # the journal's name for moving it (the publisher's)
PULL = "pull"       # the journal's name for opening the pull request

NONE = "none"
OWNED = "owned"
DIVERGED = "diverged"
NOT_OWNED = "not_owned"


def name(issue_type, basename):
    """Return the implementation branch for an issue type and a spec."""
    return f"{issue_type}/{basename}"


def discover(hub, branch_name):
    """Return what exists on GitHub under a branch name. Raises Unavailable when GitHub cannot say.

    {"branch", "head", "pulls": [{"number", "url", "author", "head"}], "revision"}: head is None
    when there is no such branch. The revision names exactly what was found,
    so that permission given for it is permission for it and nothing later.
    """
    head = hub.branch_head(branch_name)
    pulls = sorted(({"number": pull["number"], "url": pull.get("html_url"),
                     "author": (pull.get("user") or {}).get("login"),
                     "head": (pull.get("head") or {}).get("sha")}
                    for pull in hub.open_pulls(branch_name)), key=lambda pull: pull["number"])
    shown = [branch_name, head, [[pull["number"], pull["head"]] for pull in pulls]]
    return {"branch": branch_name, "head": head, "pulls": pulls,
            "revision": hashlib.sha256(json.dumps(shown).encode("utf-8")).hexdigest()[:16]}


def exists(found):
    return bool(found["head"] or found["pulls"])


def summary(found):
    """Return what a requester is shown of what exists: the branch, if there is one, and links."""
    return {"branch": found["branch"] if found["head"] else None,
            "pulls": [pull["url"] for pull in found["pulls"]]}


def ref_step(number):
    """Return the journal's step for the run's `number`-th move of its branch, counted from one."""
    return f"{number:04d}"


def _heads(run, intents):
    """Return where the run's branch may be: where its record says, or one write of its own further.

    A move of the branch that the journal holds and the record does not yet
    show is the run's own. An older commit of the run's is not a place its
    branch may be: someone moved it back.
    """
    known = set()
    if run.branch:
        known.add(run.branch.get("recorded_head"))
    for intent in intents:
        if intent.get("action") == ACTION and not run.branch:
            known.update((intent.get("expected_head"), intent.get("remote_id")))
        elif intent.get("action") == REF and intent.get("logical_step") == ref_step(len(run.commits) + 1):
            known.add(intent.get("expected_head"))
    known.discard(None)
    return known


def _began(run, branch_name, intents):
    """Say whether the run made this branch, or set out to: its record or its journal shows it."""
    if run.branch:
        return run.branch.get("name") == branch_name and run.branch.get("owner_run_id") == run.run_id
    return any(intent.get("action") == ACTION for intent in intents)


def ownership(run, found, intents, bot=None):
    """Return (NONE, OWNED, DIVERGED or NOT_OWNED; the step it concerns) for what was found.

    `run` is the target's record, or None when it has none. `intents` are the
    run's journal entries.
    """
    if not exists(found):
        return NONE, None
    if run is None or not _began(run, found["branch"], intents):
        return NOT_OWNED, STEP
    if found["head"] is None or found["head"] not in _heads(run, intents):
        return DIVERGED, STEP
    recorded = (run.pr or {}).get("number")
    opening = any(intent.get("action") == PULL for intent in intents)
    for pull in found["pulls"]:
        mine = pull["number"] == recorded or (recorded is None and opening and bot and pull["author"] == bot)
        if not mine:
            return NOT_OWNED, "pull_request"
    return OWNED, None


def reconcile(run, hub, intents):
    """Bring an owned run's record up to where its branch is, and return the head. Raises Blocked.

    The branch may be one commit ahead of the record when a write was made and
    its answer lost. That commit is the run's own, known from its journal, and
    the record is moved to it. Any other difference stops the run.
    """
    with required(STEP):
        found = discover(hub, run.branch["name"])
    held, step = ownership(run, found, intents, hub.bot)
    if held != OWNED:
        raise Blocked(step or STEP, DIVERGED if held == NONE else held, branch=run.branch["name"])
    run.branch["recorded_head"] = found["head"]
    return found["head"]


def prepare(journal, hub, run, branch_name):
    """Make the run's branch at the commit of `main` it pinned, once, and record it. Raises Blocked.

    A branch of that name that is already there and is not at that commit is
    someone else's: nothing is written to it.
    """
    if run.branch:
        return run.branch

    def write():
        hub.create_branch(branch_name, run.main_sha)
        return run.main_sha

    def probe():
        head = hub.branch_head(branch_name)
        if head is not None and head != run.main_sha:
            raise Blocked(STEP, DIVERGED, branch=branch_name)
        return head

    made = journal.perform(run, ACTION, STEP, write, probe, expected_head=run.main_sha)
    run.branch = {"name": branch_name, "starting_sha": run.main_sha, "recorded_head": made,
                  "owner_run_id": run.run_id}
    return run.branch
