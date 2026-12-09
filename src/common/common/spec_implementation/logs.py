"""One line in the log for each thing the workflow did, and nothing in it that should not be there.

Every part of the workflow reports through `outcome`: what happened, as one
fixed word, the run it happened to, and a few named facts. A line is built
only from:

- the run's IDs, generation and state, and the spec's directory;
- facts under names listed here (`FIELDS`), each a number, a yes or no, a
  fixed word, a commit, or a check's name as GitHub gives it.

So a credential, a file's content, a path on someone's machine, what a person
or the model wrote, and the text of a comment cannot get into a line by being
passed here: a name that is not listed is dropped, and so is a value that is
not of those kinds. The same holds for what is stored on a run; see `state`.

Where the lines go is the caller's: a function sends them through its own
logger (`use`), and anything else prints them, one JSON object to a line.
"""

import json
import logging
import re
import sys

FIELDS = frozenset((
    # what was decided, and why
    "code", "kind", "outcome", "step", "reason", "source", "why", "error",
    # which piece of work
    "mode", "job_id", "order", "tasks", "commits", "check", "comment", "milestone",
    # what on GitHub
    "sha", "head", "pull", "issue", "checks", "required", "optional", "merged",
    # a runner's request, and a tick's counts
    "method", "path", "status", "due", "advanced", "deferred", "blocked", "skipped", "failed",
))

WORD = re.compile(r"^[A-Za-z0-9_.:/#\[\]@-]{1,200}$")
MAX_NAME_CHARS = 100
MAX_ITEMS = 50

_logger = logging.getLogger("spec_implementation")
_sink = None


def use(sink):
    """Send every line through sink(event, facts) from now on. None restores printing."""
    global _sink
    _sink = sink


def _printed():
    if not _logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        _logger.addHandler(handler)
        _logger.setLevel(logging.INFO)
        _logger.propagate = False
    return _logger


def _fact(name, value):
    """Return a value as it may be logged, or None when it may not."""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        if name == "check":
            # A check's name is whatever its author chose. One line of it, and not much.
            return " ".join(value.split())[:MAX_NAME_CHARS]
        return value if WORD.match(value) else None
    if isinstance(value, (list, tuple)):
        kept = [_fact(name, item) for item in list(value)[:MAX_ITEMS]]
        return [item for item in kept if item is not None]
    return None


def line(event, run=None, **facts):
    """Return the line for one outcome, as a dictionary."""
    made = {"event": event if isinstance(event, str) and WORD.match(event) else "unnamed"}
    if run is not None:
        made.update(run_id=_fact("run_id", run.run_id), generation=run.generation,
                    repository_id=run.repository_id, spec_dir=_fact("spec_dir", run.spec_dir),
                    state=_fact("state", run.state))
    for name, value in facts.items():
        if name in FIELDS:
            made[name] = _fact(name, value)
    return made


def outcome(event, run=None, **facts):
    """Log one outcome. Logging never stops the work it reports on."""
    try:
        made = line(event, run, **facts)
        if _sink is not None:
            _sink(made["event"], {name: value for name, value in made.items() if name != "event"})
        else:
            _printed().info(json.dumps(made, sort_keys=True))
    except Exception:  # pylint: disable=broad-except
        pass
