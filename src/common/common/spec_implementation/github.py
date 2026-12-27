"""What the workflow may ask of GitHub, and nothing more.

The workflow acts as the agent's one app, the same that publishes a session's
document, with that app's client ID and key. What differs is what its tokens
may do: each names one repository and the rights listed here, whatever the app
itself has been granted, and the publisher's tokens go on asking for less. The
signing and the calls are those of common.github.app; the document publisher
is not used and not changed.

Where the workflow may work is where the app is installed, and there is no
other list. A repository is always named with its owner, and GitHub is asked
for the app's installation on that one: the same name under another owner is
another repository, with another token. Nothing is ever looked at without the
app, with another identity or with wider rights, and an address that GitHub
says has moved is not followed.

Every operation the workflow has is a method here, one for each, and there is
no other way to reach GitHub. There is no method that merges, closes or
deletes anything, none that moves a branch by force, and none that writes to
the default branch or to a workflow file.

A read tells four things apart: the answer, that the thing is not there
(None), that it could not be read just now (Unavailable), and that the app
may not read it (Denied). Something that could not be read is never taken to
be absent. Denied is final for this access: the app is not installed there or
is suspended, the rights were not granted, or GitHub conceals what must be
there. It is not asked again, and never with other rights or another
identity. GitHub conceals by saying that a thing is not there, so where that
answer would decide something, `settled` makes sure of it first.

A write tells apart a refusal (Refused: it did not happen) and no answer
(Uncertain: it may have happened, and the caller finds out before trying
again).

`required` names the step that cannot go on without what is read in it: a
denial there stops the run at that step.

A read that could not be made also says whether GitHub itself called that
temporary (`Unavailable.temporary`): a limit on the app's calls, or a failure
of GitHub's own servers, while the app set itself up or on the read. No
answer, and time running out here, are not that.

`open_issue` is how the one issue a person named is tried before anything
else is read: it opened, it did not, or GitHub is unavailable for now.
"""

import base64
import contextlib
import urllib.parse

from dataclasses import dataclass

from common.github import app as github_app
from common.github.app import API, Failed
from common.spec_implementation import Blocked

PERMISSIONS = {
    "contents": "write",       # task commits on the implementation branch
    "pull_requests": "write",  # the one pull request
    "issues": "write",         # milestone comments on the related issue
    "checks": "read",
    "statuses": "read",
    "metadata": "read",
}

PAGE = 100
MAX_PULL_FILES = 3000  # GitHub lists this many files of a pull request and no more.
MAX_PAGES = 50  # A walk longer than this is not finished, and is reported as such.
WORKFLOWS = ".github/workflows/"
ANOTHER = "another_repository"  # what GitHub has under a name is not the repository that was meant
# GitHub's words for a person who may push to a repository.
MAY_WRITE = ("write", "maintain", "admin")


# What trying to open the one issue a request names comes to.
OPENED = "opened"
NOT_OPENED = "not_opened"
TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"


class Unavailable(Exception):
    """A read could not be made. Why is one fixed word; retry_after is seconds, when GitHub said.

    temporary is whether GitHub itself answered that it is for now.
    """

    def __init__(self, reason, retry_after=None, temporary=False):
        super().__init__(reason)
        self.reason = reason
        self.retry_after = retry_after
        self.temporary = bool(temporary)


class Denied(Unavailable):
    """The app may not read it, and asking again changes nothing. Why is one fixed word."""


class AccessDenied(Blocked):
    """A step cannot go on because the app is denied what it needs there."""


@contextlib.contextmanager
def required(step):
    """Everything read in here is needed for a step: what is denied stops it there (AccessDenied)."""
    denied = None
    try:
        yield
    except Denied as error:
        denied = error.reason
    if denied is not None:
        raise stopped(step, denied)


def stopped(step, why):
    """Return the blocker for a step that was denied what it needs."""
    return AccessDenied(step, why if why == ANOTHER else "denied", why=why)


@dataclass(frozen=True)
class IssueOpening:
    """What trying to open one issue came to. why is one fixed word, for the log."""

    number: int
    outcome: str
    why: str = None

    @property
    def opened(self):
        return self.outcome == OPENED


class Refused(Exception):
    """GitHub refused a write. It did not happen."""

    def __init__(self, reason, status=None):
        super().__init__(reason)
        self.reason = reason
        self.status = status


class Uncertain(Exception):
    """A write was sent and no answer came. It may have happened."""


class ImplementationApp(github_app.App):
    """The agent's app, asking for the rights the workflow needs and no others, one repository at a time."""

    permissions = PERMISSIONS
    exact = True

    def __init__(self, **parts):
        super().__init__(None, **parts)  # no organisation: each repository is named with its owner


class ReadingApp(ImplementationApp):
    """The same app, asking only to read. It is what answers a person in a conversation:
    nothing is written to GitHub there, so its token cannot write."""

    permissions = {name: "read" for name in PERMISSIONS}


def _why(status, headers, answer=None):
    """Return one fixed word for a read that was not answered as hoped."""
    if github_app._slowed(status, answer):
        return "unavailable"
    reason = github_app._reason(status, headers)
    return "forbidden" if reason == "cannot_write" else reason


def whole(value):
    """Say whether a value is an ID or a number as GitHub gives one."""
    return type(value) is int and value > 0  # True is no number here


def _seconds(headers):
    try:
        return int(headers.get("retry-after"))
    except (TypeError, ValueError):
        return None


class GitHub:
    """The workflow's operations on one repository, named `<owner>/<name>`."""

    def __init__(self, app, slug):
        self.app = app
        self.slug = slug  # as it was written, until GitHub has said how it is spelled (`about`)
        self._handle = None
        self.bot = None

    # --- calling --------------------------------------------------------------

    def _open(self):
        """Return a connection with time left on it. One lasts for one publication's time."""
        if self._handle is None or self._handle.deadline - self.app.clock() < github_app.CALL_SECONDS:
            self._handle = self.app.open(self.slug)
        self._handle.connect()
        self.bot = self._handle.bot
        return self._handle

    def _call(self, method, path, body=None, write=False):
        handle = self._open()
        return self.app._call(method, handle._base() + path, handle._token, body,
                              handle.deadline, write=write)

    def _denial(self, reason):
        """Return the denial, and keep nothing that was given before it: access may be given back."""
        self.app.forget(self.slug)
        self._handle = None
        return Denied(reason)

    def _get(self, path):
        try:
            return self._call("GET", path)
        except Failed as error:
            failed = error
        if failed.denied:
            raise self._denial(failed.reason)
        raise Unavailable(failed.reason, temporary=failed.temporary)

    def _unread(self, status, headers, answer=None):
        """Return what an answer that is not the one hoped for comes to."""
        why = _why(status, headers, answer)
        if github_app._denied(status, headers, answer):
            return self._denial(why)
        return Unavailable(why, _seconds(headers),
                           github_app._temporary(status, headers) or github_app._slowed(status, answer))

    def settled(self, found):
        """Return what a read gave. If that is None, GitHub was asked whether the repository is still to be seen.

        A repository the app has just lost answers that nothing is there.
        Raises Denied then, and None is an absence that may be relied on.
        """
        if found is None:
            self.about()
        return found

    def _read(self, path, absent=(404,)):
        """Return the parsed answer, or None when the thing is not there.

        Where a thing that is not there is no answer to be had (`absent` is
        empty), GitHub saying so is a denial: it conceals what the app may not see.
        """
        status, headers, parsed = self._get(path)
        if status == 200:
            return parsed
        if status in absent:
            return None
        raise self._unread(status, headers, parsed)

    def _walk(self, path, items=None):
        """Return every item of a list GitHub gives in pages, or raise Unavailable.

        A walk that cannot be finished gives nothing: part of a list would pass
        for all of it.
        """
        found, joiner = [], "&" if "?" in path else "?"
        for page in range(1, MAX_PAGES + 1):
            answer = self._read(f"{path}{joiner}per_page={PAGE}&page={page}", absent=())
            batch = answer.get(items) if items else answer
            if not isinstance(batch, list):
                raise Unavailable("unavailable")
            found.extend(batch)
            if len(batch) < PAGE:
                return found
        raise Unavailable("incomplete")

    def _write(self, method, path, body, accept):
        try:
            status, headers, parsed = self._call(method, path, body, write=True)
        except Failed as failed:
            if failed.reason == "unavailable":
                raise Uncertain() from None
            raise Refused(failed.reason) from None
        if status in accept and isinstance(parsed, dict):
            return parsed
        if status >= 500:
            raise Uncertain()
        raise Refused(github_app._reason(status, headers), status)

    @staticmethod
    def _quote(text):
        return urllib.parse.quote(str(text), safe="/")

    # --- reading --------------------------------------------------------------

    def about(self):
        """Return the repository's own ID, name and default branch.

        An answer that is not about the repository asked for, or does not say
        which one it is about, is not used. One about another repository is a
        denial: the one that was asked for is not to be had under this name.
        """
        found = self._read("", absent=())
        found = found if isinstance(found, dict) else {}
        slug, default = found.get("full_name"), found.get("default_branch")
        if not whole(found.get("id")) or not isinstance(slug, str) or not isinstance(default, str):
            raise Unavailable("unreadable")
        if slug.lower() != self.slug.lower():
            raise self._denial(ANOTHER)
        self.slug = slug
        return {"id": found["id"], "slug": slug, "default_branch": default}

    def issue(self, number):
        return self._read(f"/issues/{int(number)}")

    def open_issue(self, number):
        """Try once to read the issue a person named, and return what that came to.

        It opened when GitHub gave an issue with an ID of its own and that
        number, and it is not a pull request. Anything else did not open, and
        why is not told apart for the person: not there, not allowed, no
        answer and an answer that is not that issue are the same to them.
        Only GitHub saying it is unavailable for now is set apart. The address
        the person wrote is never fetched, and nothing is tried again.
        """
        number = int(number)
        try:
            found = self.issue(number)
        except Unavailable as unavailable:
            return IssueOpening(number, TEMPORARILY_UNAVAILABLE if unavailable.temporary else NOT_OPENED,
                                unavailable.reason)
        if found is None:
            return IssueOpening(number, NOT_OPENED, "not_visible")
        if not isinstance(found, dict) or not whole(found.get("id")) or found.get("number") != number \
                or not whole(found.get("number")):
            return IssueOpening(number, NOT_OPENED, "unreadable")
        if "pull_request" in found:
            return IssueOpening(number, NOT_OPENED, "not_an_issue")
        return IssueOpening(number, OPENED)

    def issues(self):
        """Return every issue of the repository, open or not. Pull requests are left out."""
        return [issue for issue in self._walk("/issues?state=all") if "pull_request" not in issue]

    def all_issue_comments(self):
        """Return every comment on every issue of the repository."""
        return self._walk("/issues/comments")

    def comments(self, number):
        return self._walk(f"/issues/{int(number)}/comments")

    def review_comments(self, number):
        return self._walk(f"/pulls/{int(number)}/comments")

    def comment(self, comment_id, review=False):
        """Return one comment as it now is, or None when it has been removed."""
        return self._read(f"/{'pulls' if review else 'issues'}/comments/{int(comment_id)}")

    def timeline(self, number):
        return self._walk(f"/issues/{int(number)}/timeline")

    def pull(self, number):
        return self._read(f"/pulls/{int(number)}")

    def pull_files(self, number):
        """Return the paths a pull request changed. For a renamed file, both what it was and what it is.

        All of them or none: raises Unavailable when there may be more than GitHub lists.
        """
        listed = self._walk(f"/pulls/{int(number)}/files")
        if len(listed) >= MAX_PULL_FILES:
            raise Unavailable("incomplete")
        paths = set()
        for changed in listed:
            if not isinstance(changed, dict) or not isinstance(changed.get("filename"), str) \
                    or not isinstance(changed.get("previous_filename", ""), str):
                raise Unavailable("unreadable")
            paths.update(changed[name] for name in ("filename", "previous_filename") if changed.get(name))
        return sorted(paths)

    def open_pulls(self, branch):
        head = urllib.parse.quote(f"{self.slug.partition('/')[0]}:{branch}", safe="")
        return self._walk(f"/pulls?state=open&head={head}")

    def branch_head(self, branch):
        """Return the commit a branch is at, or None when there is no such branch."""
        found = self._read(f"/git/ref/heads/{self._quote(branch)}")
        return found["object"]["sha"] if found else None

    def branch(self, branch):
        """Return a branch with what protects it, or None."""
        return self._read(f"/branches/{self._quote(branch)}")

    def rules(self, branch):
        return self._walk(f"/rules/branches/{self._quote(branch)}")

    def commit(self, sha):
        return self._read(f"/commits/{sha}")

    def file(self, path, ref):
        """Return a file's text at a commit, or None when it is not there."""
        found = self._read(f"/contents/{self._quote(path)}?ref={urllib.parse.quote(ref, safe='')}")
        if found is None:
            return None
        if not isinstance(found, dict) or found.get("type") != "file" or found.get("encoding") != "base64":
            raise Unavailable("unreadable")
        try:
            return base64.b64decode(found["content"]).decode("utf-8")
        except (ValueError, KeyError):
            raise Unavailable("unreadable") from None

    def directory(self, path, ref):
        """Return the names of the directories in a directory at a commit, or None when it is not there."""
        found = self._read(f"/contents/{self._quote(path)}?ref={urllib.parse.quote(ref, safe='')}")
        if found is None:
            return None
        if not isinstance(found, list):
            raise Unavailable("unreadable")
        if len(found) >= 1000:
            raise Unavailable("incomplete")  # GitHub lists a thousand entries and no more
        return sorted(entry["name"] for entry in found if entry.get("type") == "dir")

    def check_runs(self, sha):
        return self._walk(f"/commits/{sha}/check-runs", items="check_runs")

    def statuses(self, sha):
        found = self._read(f"/commits/{sha}/status", absent=())
        return found.get("statuses") or []

    def permission(self, login):
        """Return what a person may do in the repository, and GitHub's own ID for them."""
        found = self._read(f"/collaborators/{urllib.parse.quote(login, safe='')}/permission")
        if not found:
            return {"permission": "none", "user_id": None}
        return {"permission": found.get("permission") or "none",
                "user_id": (found.get("user") or {}).get("id")}

    def checkout(self, sha):
        """Return the repository at one commit, as a gzipped tar archive."""
        status, headers, answer = self._get(f"/tarball/{sha}")
        where = headers.get("location")
        if status != 302:
            raise self._unread(status, headers, answer)
        if not where:
            raise Unavailable("unreadable")
        content = None
        try:
            # The address is good for a short while and for this archive only, so no token goes with it.
            answered, _, content = self.app.send(
                "GET", where, {"User-Agent": github_app.USER_AGENT}, None, github_app.CALL_SECONDS)
            content = content if answered == 200 else None
        except Exception:
            pass
        if content is None:
            raise Unavailable("unavailable")
        return content

    # --- writing --------------------------------------------------------------

    def post_comment(self, number, body):
        """Post a comment on an issue. Return its ID."""
        return self._write("POST", f"/issues/{int(number)}/comments", {"body": body}, (201,))["id"]

    def create_commit(self, parent, message, changes):
        """Make a commit on top of `parent` and return its SHA. No branch is moved.

        changes is {path: bytes, or None to remove the file}. A commit that no
        branch points at is seen by nobody, so making one twice does no harm.
        None is made of files that are all as they were already: Refused, with
        the reason `no_changes`.
        """
        if any(path.startswith(WORKFLOWS) for path in changes):
            raise Refused("workflow_file")
        base = self.commit(parent)
        if base is None:
            raise Refused("no_parent")
        entries = []
        for path, content in sorted(changes.items()):
            entry = {"path": path, "mode": "100644", "type": "blob", "sha": None}
            if content is not None:
                blob = self._write("POST", "/git/blobs", {
                    "content": base64.b64encode(content).decode("ascii"), "encoding": "base64"}, (201,))
                entry["sha"] = blob["sha"]
            entries.append(entry)
        tree = self._write("POST", "/git/trees", {
            "base_tree": base["commit"]["tree"]["sha"], "tree": entries}, (201,))
        if tree["sha"] == base["commit"]["tree"]["sha"]:
            raise Refused("no_changes")
        made = self._write("POST", "/git/commits", {
            "message": message, "tree": tree["sha"], "parents": [parent]}, (201,))
        return made["sha"]

    def _not_default(self, branch):
        if branch in ("main", "master") or branch == self.about()["default_branch"]:
            raise Refused("default_branch")

    def create_branch(self, branch, sha):
        """Make a branch at a commit. It is refused when the branch is already there."""
        self._not_default(branch)
        self._write("POST", "/git/refs", {"ref": f"refs/heads/{branch}", "sha": sha}, (201,))

    def advance_branch(self, branch, sha):
        """Move a branch forward to a commit that follows the one it is at. Never by force.

        Return the commit GitHub says the branch is at afterwards.
        """
        self._not_default(branch)
        moved = self._write("PATCH", f"/git/refs/heads/{self._quote(branch)}", {"sha": sha, "force": False}, (200,))
        return (moved.get("object") or {}).get("sha")

    def open_pull(self, title, head, base, body):
        """Open a pull request and return it."""
        return self._write("POST", "/pulls", {"title": title, "head": head, "base": base, "body": body}, (201,))
