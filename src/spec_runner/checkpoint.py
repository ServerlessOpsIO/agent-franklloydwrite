"""The runner's copy of the repository: unpacking it, and telling what the skill changed in it.

Nothing here talks to anyone. The functions take a folder and say what is in
it: where the one command is defined, which tasks are marked done, and which
files differ from the last state the coordinator published. Changes are
packed in the form the coordinator reads:

    {"version": 1, "changes": [{"path": ..., "content": <base64>}, {"path": ..., "delete": true}]}

A change the coordinator could never publish stops the work here, with a
reason, so that it is reported and not left out: a file under .git or among
the workflow files, a link, a file or a group of files that is too large.
"""

import base64
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
from pathlib import Path

VERSION = 1

# Where the one command may be defined. The same list as the coordinator's (jobs.SKILL_PATHS).
SKILL_PATHS = (".claude/skills/specify-implement/SKILL.md", ".claude/commands/specify-implement.md")
SKILL_NAME = "specify-implement"

MAX_CHECKOUT_BYTES = 1024 * 1024 * 1024  # unpacked
MAX_CHECKOUT_FILES = 50_000
MAX_CHANGED_FILES = 500
NEVER = (".git/", ".github/workflows/")

TASK_DONE = re.compile(r"^\s*[-*]\s+\[[xX]\]\s+(T\d{3,5})\b", re.MULTILINE)
TASK_ANY = re.compile(r"^\s*[-*]\s+\[[ xX]\]\s+(T\d{3,5})\b", re.MULTILINE)
LINK = "link:"


class Unusable(Exception):
    """The checkout, or what was changed in it, cannot be worked with. The reason is one fixed word."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


# --- the checkout ---------------------------------------------------------------


def extract(archive, into):
    """Unpack a repository archive below `into` and return the folder that is the repository.

    The archive is GitHub's: one folder with the repository in it. Nothing is
    written outside `into`, whatever the archive says.
    """
    into = Path(into)
    into.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as packed:
            members = packed.getmembers()
            if len(members) > MAX_CHECKOUT_FILES or sum(member.size for member in members) > MAX_CHECKOUT_BYTES:
                raise Unusable("checkout_too_large")
            # The "data" filter refuses absolute paths, paths and links that leave the folder, and devices.
            packed.extractall(into, members=members, filter="data")
    except (tarfile.TarError, OSError, EOFError):
        raise Unusable("checkout_unreadable") from None
    folders = [entry for entry in into.iterdir() if entry.is_dir() and not entry.is_symlink()]
    if len(folders) != 1 or len(list(into.iterdir())) != 1:
        raise Unusable("checkout_unreadable")
    return folders[0]


def prepare(root, branch):
    """Make the checkout a git repository on the job's branch, with what was fetched as its one commit.

    A skill's own scripts expect a repository and a branch. Nothing made here
    is published, and nothing can be: there is no remote and no credential.
    Return whether it could be done; the work goes on either way.
    """
    identity = ["-c", "user.name=spec-runner", "-c", "user.email=spec-runner@localhost", "-c", "commit.gpgsign=false"]
    try:
        for command in (["init", "--quiet", "--initial-branch", branch],
                        ["add", "--all"],
                        [*identity, "commit", "--quiet", "--allow-empty", "--message", "The pinned checkout"]):
            subprocess.run(["git", *command], cwd=root, check=True, capture_output=True, timeout=300)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def skill(root):
    """Return (path, SHA-256) of the one command in a checkout, or None when it is not defined there."""
    for path in SKILL_PATHS:
        held = Path(root) / path
        if held.is_file() and not held.is_symlink():
            return path, hashlib.sha256(held.read_bytes()).hexdigest()
    return None


# --- what is in it ----------------------------------------------------------------


def _listed(root):
    """Return the files of a checkout, as git sees them: tracked or new, and not ignored."""
    try:
        found = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root, check=True, capture_output=True, timeout=300).stdout
        return sorted({name for name in found.decode("utf-8", "surrogateescape").split("\0") if name})
    except (OSError, subprocess.SubprocessError):
        pass
    names = []
    for folder, folders, files in os.walk(root):
        folders[:] = [name for name in folders if name != ".git"]
        names.extend(os.path.relpath(os.path.join(folder, name), root) for name in files)
    return sorted(names)


def snapshot(root):
    """Return {path: what the file holds, as a digest} for every file of a checkout."""
    root, found = Path(root), {}
    for name in _listed(root):
        held = root / name
        if held.is_symlink():
            found[name] = LINK + os.readlink(held)
        elif held.is_file():
            found[name] = hashlib.sha256(held.read_bytes()).hexdigest()
    return found


def changed(before, root, limit):
    """Return (what differs from a snapshot, the snapshot now): {path: bytes, or None for a removed file}.

    Raises Unusable for a change that cannot be published.
    """
    root, now = Path(root), snapshot(root)
    paths = sorted(path for path in set(before) | set(now) if before.get(path) != now.get(path))
    if len(paths) > MAX_CHANGED_FILES:
        raise Unusable("too_many_files")
    changes, size = {}, 0
    for path in paths:
        if "\\" in path or any(path == never.rstrip("/") or path.startswith(never) for never in NEVER):
            raise Unusable("workflow_file" if path.startswith(".github/") else "forbidden_path")
        if path not in now:
            changes[path] = None
            continue
        if now[path].startswith(LINK):
            raise Unusable("unsupported_file")
        data = (root / path).read_bytes()
        size += len(data)
        if size > limit:
            raise Unusable("too_large")
        changes[path] = data
    return changes, now


def pack(changes):
    """Return changes as the coordinator reads them."""
    entries = [{"path": path, "delete": True} if data is None else
               {"path": path, "content": base64.b64encode(data).decode("ascii")}
               for path, data in sorted(changes.items())]
    return json.dumps({"version": VERSION, "changes": entries}, sort_keys=True).encode("utf-8")


# --- the tasks --------------------------------------------------------------------


def _ids(pattern, text):
    seen = []
    for found in pattern.finditer(text or ""):
        if found.group(1) not in seen:
            seen.append(found.group(1))
    return seen


def tasks(root, spec_dir):
    """Return (the task IDs of the spec's tasks.md, those marked done), or (None, None) without the file."""
    held = Path(root) / spec_dir / "tasks.md"
    if not held.is_file() or held.is_symlink():
        return None, None
    text = held.read_text(encoding="utf-8", errors="replace")
    return _ids(TASK_ANY, text), _ids(TASK_DONE, text)


# --- acknowledgements ---------------------------------------------------------------

SHA = re.compile(r"^[0-9a-f]{40}$")


def acknowledged(ack, job_id, parent, status):
    """Return the commit a unit was published as, or None when the answer is not that unit's acknowledgement.

    The next unit is built on that commit. An acknowledgement for another
    job, another parent or another kind of result is not taken for this one.
    """
    if not isinstance(ack, dict) or ack.get("job_id") != job_id or ack.get("blocked"):
        return None
    sha = ack.get("sha")
    if not isinstance(sha, str) or not SHA.match(sha):
        return None
    if ack.get("parent") != parent or ack.get("status") != status:
        return None
    return sha
