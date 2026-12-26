"""What the tests of the spec implementation workflow stand on.

Nothing here reaches GitHub or AWS. There is:

- a clock the test moves;
- a stand-in for GitHub that answers the calls the workflow makes, keeps every
  call, and fails the test on a call it does not know, a forced update, a
  write to the default branch or to a workflow file, and a merge;
- several of those joined as one GitHub, for repositories of different owners;
- a table held in memory;
- a stand-in for an attempt, which plays the target repository's skill from a
  script and records what it was asked to run;
- a repository arranged as a finished Plan phase leaves it, and requests for it.

The stand-in for GitHub can be told to fail a call (`fail`: a status and its
headers, or no answer at all) and to answer one with something else
(`answer`). `asked` and `reads` give the calls in order, so a test can tell
the choice of an issue, its opening, and what was read after it apart.

Modules of the workflow are imported inside the fixtures, so a test file can
be collected before the module it is about exists.
"""

import base64
import hashlib
import io
import json
import re
import tarfile
import time
import urllib.parse

import pytest

API = "https://api.github.com"
CODELOAD = "https://codeload.github.test"
ERROR_TEXT = "GITHUB-ERROR-TEXT-that-must-never-be-repeated"
WRITES = ("POST", "PUT", "PATCH", "DELETE")

ORG = "ExampleOrg"
REPO = "shop"
SLUG = f"{ORG}/{REPO}"
SPEC = "checkout-flow"
SPEC_DIR = f"specs/{SPEC}"
ISSUE = 7
PLAN_PULL = 5
BRANCH = f"feature/{SPEC}"
BOT_SLUG = "implementer"
BOT = f"{BOT_SLUG}[bot]"
BOT_ID = 9000

REQUESTER = {"login": "ana", "id": 101}
WRITER = {"login": "ben", "id": 102}
REVIEWER = {"login": "caro", "id": 103}
STRANGER = {"login": "dov", "id": 104}

TASKS = """# Tasks: Checkout flow

- [ ] T001 Add the cart total in `src/cart.py`
- [ ] T002 [P] Add the receipt in `src/receipt.py`
- [ ] T003 Document both in `README.md`
"""
TASKS_MD = f"{SPEC_DIR}/tasks.md"
SKILL_PATH = ".claude/skills/speckit-implement/SKILL.md"
SKILL = "---\nname: speckit-implement\ndescription: Implement the tasks.\n---\nDo the tasks.\n"


def stamp(seconds):
    """A time as GitHub writes one."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def sha(*parts):
    return hashlib.sha1("\x00".join(str(part) for part in parts).encode()).hexdigest()


class Clock:
    """A clock the test moves. Sleeping moves it too."""

    def __init__(self, now=1_800_000_000.0):
        self.now = now

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def advance(self, seconds):
        self.now += seconds


class FakeGitHub:
    """One repository on GitHub, as the workflow's app sees it."""

    def __init__(self, clock, org=ORG, name=REPO, repo_id=1001, installation=4242):
        self.clock = clock
        self.org, self.name, self.repo_id = org, name, repo_id
        self.installation = installation
        self.default = "main"
        self.installed = True
        self.gone = False      # whether the app lost the repository: nothing of it is to be seen any more
        self.commits = {}      # sha -> {"files", "parents", "message", "author"}
        self.trees = {}        # sha -> files
        self.blobs = {}        # sha -> text
        self.branches = {}     # name -> sha
        self.issues = {}       # number -> issue
        self.comments = {}     # id -> comment
        self.pulls = {}        # number -> pull
        self.timelines = {}    # issue number -> [events]
        self.required = {}     # branch -> [{"context", "integration_id"}] from rules
        self.protected = {}    # branch -> [{"context", "app_id"}] from classic protection
        self.check_runs = {}   # sha -> [{"id", "name", "status", "conclusion", "app_id"}]
        self.statuses = {}     # sha -> [{"id", "context", "state"}]
        self.permissions = {}  # login -> (permission, user id)
        self.calls = []        # (method, path, is a write)
        self.tokens = {}
        self.token_requests = []
        self.broken = []
        self._failures = []
        self._answers = []
        self._next = 100
        root = self._commit({"README.md": "# A shop\n"}, [], "first", "a-person")
        self.branches[self.default] = root

    # --- arranging ------------------------------------------------------------

    def _id(self):
        self._next += 1
        return self._next

    def _commit(self, files, parents, message, author):
        commit = sha("commit", json.dumps(files, sort_keys=True), parents, message, len(self.commits))
        self.commits[commit] = {"files": dict(files), "parents": list(parents), "message": message,
                                "author": author}
        self.trees[sha("tree", json.dumps(files, sort_keys=True))] = dict(files)
        return commit

    def files(self, ref):
        return self.commits[self.branches.get(ref, ref)]["files"]

    def push(self, branch, files, author="a-person", message="a change"):
        """Put a commit on a branch as a person would, making the branch from main if need be."""
        parent = self.branches.get(branch, self.branches[self.default])
        merged = {**self.commits[parent]["files"], **files}
        merged = {path: text for path, text in merged.items() if text is not None}
        self.branches[branch] = self._commit(merged, [parent], message, author)
        return self.branches[branch]

    def history(self, branch):
        """The commits of a branch that main does not have, oldest first."""
        on_main, found, at = set(), [], self.branches[self.default]
        while at:
            on_main.add(at)
            at = (self.commits[at]["parents"] or [None])[0]
        at = self.branches[branch]
        while at and at not in on_main:
            found.append(at)
            at = (self.commits[at]["parents"] or [None])[0]
        return list(reversed(found))

    def add_issue(self, number, body="", type_name="Feature", state="open"):
        self.issues[number] = {"id": 5000 + number, "number": number, "body": body, "state": state,
                               "type": {"name": type_name} if type_name else None, "pull": False}
        self.timelines.setdefault(number, [])
        return self.issues[number]

    def add_comment(self, number, body, user=None, kind="issue"):
        user = user or {"login": "a-person", "id": 1}
        comment = {"id": self._id(), "number": number, "body": body, "kind": kind,
                   "user": {"login": user["login"], "id": user["id"],
                            "type": "Bot" if user["login"].endswith("[bot]") else "User"},
                   "created_at": stamp(self.clock()), "updated_at": stamp(self.clock())}
        self.comments[comment["id"]] = comment
        return comment

    def edit_comment(self, comment_id, body):
        self.clock.advance(1)
        self.comments[comment_id].update(body=body, updated_at=stamp(self.clock()))

    def delete_comment(self, comment_id):
        del self.comments[comment_id]

    def add_pull(self, number, head, base="main", merged=False, state=None, user="a-person",
                 head_repo_id=None, reviewers=(), files=()):
        """files are the paths it changed; a renamed one is a pair, (what it was, what it is)."""
        state = state or ("closed" if merged else "open")
        self.issues[number] = {"id": 5000 + number, "number": number, "body": "", "state": state,
                               "type": None, "pull": True}
        self.pulls[number] = {"id": 7000 + number, "number": number, "head": head, "base": base,
                              "state": state, "merged": merged, "user": user,
                              "head_repo_id": head_repo_id or self.repo_id,
                              "reviewers": [dict(person) for person in reviewers],
                              "title": "", "body": "", "merge_sha": None, "files": list(files)}
        return self.pulls[number]

    def link(self, issue, pull):
        """Record on the issue that a pull request refers to it, as GitHub's timeline does."""
        self.timelines.setdefault(issue, []).append({
            "event": "cross-referenced",
            "source": {"type": "issue", "issue": {
                "number": pull, "pull_request": {"url": f"{API}/repos/{self.org}/{self.name}/pulls/{pull}"},
                "repository": {"id": self.repo_id}}}})

    def allow(self, person, permission="write"):
        self.permissions[person["login"]] = (permission, person["id"])

    def require(self, context, branch="main", app_id=None, classic=False):
        if classic:
            self.protected.setdefault(branch, []).append({"context": context, "app_id": app_id})
        else:
            self.required.setdefault(branch, []).append({"context": context, "integration_id": app_id})

    def check(self, commit, name, conclusion=None, app_id=15368):
        """Report a check run on a commit. No conclusion means it is still running."""
        runs = [run for run in self.check_runs.get(commit, []) if run["name"] != name]
        runs.append({"id": self._id(), "name": name, "app_id": app_id,
                     "status": "completed" if conclusion else "in_progress", "conclusion": conclusion})
        self.check_runs[commit] = runs

    def status(self, commit, context, state):
        kept = [status for status in self.statuses.get(commit, []) if status["context"] != context]
        self.statuses[commit] = kept + [{"id": self._id(), "context": context, "state": state}]

    def fail(self, on, status=None, headers=None, timeout=False, after=0, applied=False, times=1):
        """Make a later call fail: one whose "METHOD path" holds `on`, after `after` such calls.

        applied=True does the write first and then loses the answer, as when
        GitHub accepted a write and the connection dropped.
        """
        self._failures.append({"on": on, "status": status, "headers": headers or {},
                               "timeout": timeout, "after": after, "applied": applied, "times": times})

    def answer(self, on, payload, status=200):
        """Answer every later call that is exactly "METHOD path" (the query left off) with this,
        in place of what is here.

        For an answer GitHub should not give and might: an issue without its
        ID, or another issue than the one asked for.
        """
        self._answers.append({"on": on, "status": status, "payload": payload})

    # --- looking --------------------------------------------------------------

    def asked(self):
        """Every call, in order, as "METHOD path" with the query left off."""
        return [f"{method} {path.partition('?')[0]}" for method, path, _ in self.calls]

    def reads(self):
        """What was read from the repository, in order, without the app's own setting up."""
        prefix = f"GET /repos/{self.org}/{self.name}"
        return [call[len(prefix):] for call in self.asked()
                if call.startswith(prefix) and not call.endswith("/installation")]

    def writes(self):
        """Every call that changed the repository, in order. Asking for a token changes nothing."""
        return [(method, path) for method, path, write in self.calls
                if write and not path.startswith("/app/")]

    def changes(self):
        """The writes a person would see: refs moved, pull requests opened and comments posted."""
        seen = ("/git/refs", "/pulls", "/comments")
        return [(method, path) for method, path in self.writes()
                if any(part in path for part in seen)]

    def issue_comments(self, number, by=BOT):
        return [comment for comment in self.comments.values()
                if comment["number"] == number and comment["kind"] == "issue"
                and comment["user"]["login"] == by]

    def open_pulls(self, head=None):
        return [pull for pull in self.pulls.values()
                if pull["state"] == "open" and head in (None, pull["head"])]

    def check_rules(self):
        """Fail the test if the workflow asked for something GitHub's stand-in forbids or does not know."""
        assert self.broken == [], self.broken

    # --- answering ------------------------------------------------------------

    def send(self, method, url, headers, body, timeout):
        if url.startswith(CODELOAD):
            return 200, {}, self._tarball(url.rsplit("/", 1)[1])
        assert url.startswith(API), url
        path = url[len(API):]
        self.calls.append((method, path, method in WRITES))
        failure = self._failing(method, path)
        if failure and not failure["applied"]:
            if failure["timeout"]:
                raise TimeoutError(ERROR_TEXT)
            return failure["status"], failure["headers"], json.dumps({"message": ERROR_TEXT}).encode()
        for given in self._answers:
            if given["on"] == f"{method} {path.partition('?')[0]}":
                return given["status"], {}, json.dumps(given["payload"]).encode()
        try:
            answer = self._route(method, path, headers, json.loads(body) if body else None)
        except AssertionError as broken:
            self.broken.append(f"{method} {path}: {broken}")
            raise
        if failure:
            raise TimeoutError(ERROR_TEXT)
        status, extra, content = answer if len(answer) == 3 else (answer[0], {}, answer[1])
        return status, extra, json.dumps(content).encode()

    def _failing(self, method, path):
        for failure in self._failures:
            if failure["on"] in f"{method} {path}":
                if failure["after"]:
                    failure["after"] -= 1
                    return None
                failure["times"] -= 1
                if failure["times"] <= 0:
                    self._failures.remove(failure)
                return failure
        return None

    def _error(self, status, message=""):
        return status, {"message": f"{message} {ERROR_TEXT}"}

    def _route(self, method, path, headers, body):
        value = headers.get("Authorization", "")
        bearer = value[len("Bearer "):] if value.startswith("Bearer ") else None
        path, _, query = path.partition("?")
        query = dict(urllib.parse.parse_qsl(query))

        if re.fullmatch(r"/app/installations/\d+/access_tokens", path) and method == "POST":
            self.token_requests.append(body)
            if [name.lower() for name in body.get("repositories") or []] != [self.name.lower()]:
                return self._error(422)
            token = f"ghs_fake_{self.repo_id}_{len(self.tokens) + 1}_SECRET-TOKEN"
            self.tokens[token] = True
            return 201, {"token": token, "expires_at": "2099-01-01T00:00:00Z"}

        found = re.fullmatch(r"/repos/([^/]+)/([^/]+)(/.*)?", path)
        assert found, f"The stand-in for GitHub does not know {method} {path}"
        mine = found.group(1).lower() == self.org.lower() and found.group(2).lower() == self.name.lower()
        rest = found.group(3) or ""
        if rest == "/installation" and method == "GET":
            if not (mine and self.installed) or self.gone:
                return self._error(404, "Not Found")
            return 200, {"id": self.installation, "app_slug": BOT_SLUG, "suspended_at": None}
        if bearer is None or not mine or self.gone:
            return self._error(404, "Not Found")
        if bearer not in self.tokens:
            return self._error(401, "Bad credentials")
        return self._repository(method, rest, query, body)

    def _repository(self, method, rest, query, body):
        get, post = method == "GET", method == "POST"

        def match(pattern):
            return re.fullmatch(pattern, rest)

        if rest == "" and get:
            return 200, {"id": self.repo_id, "full_name": f"{self.org}/{self.name}",
                         "default_branch": self.default}

        # --- issues and comments ---
        if rest == "/issues" and get:
            assert query.get("state") == "all", "the walk of issues must be of all of them"
            return 200, self._page([self._issue_json(issue) for issue in self.issues.values()], query)
        if rest == "/issues/comments" and get:
            listed = [c for c in self.comments.values() if c["kind"] == "issue"]
            return 200, self._page([self._comment_json(c) for c in listed], query)
        if (found := match(r"/issues/comments/(\d+)")) and get:
            comment = self.comments.get(int(found.group(1)))
            if not comment or comment["kind"] != "issue":
                return self._error(404, "Not Found")
            return 200, self._comment_json(comment)
        if (found := match(r"/pulls/comments/(\d+)")) and get:
            comment = self.comments.get(int(found.group(1)))
            if not comment or comment["kind"] != "review":
                return self._error(404, "Not Found")
            return 200, self._comment_json(comment)
        if (found := match(r"/issues/(\d+)")) and get:
            issue = self.issues.get(int(found.group(1)))
            return (200, self._issue_json(issue)) if issue else self._error(404, "Not Found")
        if (found := match(r"/issues/(\d+)/comments")):
            number = int(found.group(1))
            if number not in self.issues:
                return self._error(404, "Not Found")
            if get:
                listed = [c for c in self.comments.values() if c["number"] == number and c["kind"] == "issue"]
                return 200, self._page([self._comment_json(c) for c in listed], query)
            if post:
                assert set(body) == {"body"}, "a comment is its text and nothing else"
                comment = self.add_comment(number, body["body"], {"login": BOT, "id": BOT_ID})
                return 201, self._comment_json(comment)
        if (found := match(r"/issues/(\d+)/timeline")) and get:
            return 200, self._page(self.timelines.get(int(found.group(1)), []), query)

        # --- pull requests ---
        if rest == "/pulls" and get:
            owner, _, head = query.get("head", ":").partition(":")
            assert query.get("state") in ("open", "all")
            listed = [p for p in self.pulls.values() if p["head"] == head
                      and (query["state"] == "all" or p["state"] == "open")]
            return 200, self._page([self._pull_json(p) for p in listed], query)
        if rest == "/pulls" and post:
            assert set(body) == {"title", "head", "base", "body"}, "no reviewer, label or draft is given"
            assert body["base"] == self.default, "a pull request is opened against main"
            assert body["head"] in self.branches
            if self.open_pulls(body["head"]):
                return self._error(422, "A pull request already exists")
            number = self._id()
            pull = self.add_pull(number, body["head"], body["base"], user=BOT)
            pull.update(title=body["title"], body=body["body"])
            return 201, self._pull_json(pull)
        if (found := match(r"/pulls/(\d+)")) and get:
            pull = self.pulls.get(int(found.group(1)))
            return (200, self._pull_json(pull)) if pull else self._error(404, "Not Found")
        if (found := match(r"/pulls/(\d+)/files")) and get:
            pull = self.pulls.get(int(found.group(1)))
            if not pull:
                return self._error(404, "Not Found")
            changed = [{"filename": path, "status": "modified"} if isinstance(path, str) else
                       {"filename": path[1], "previous_filename": path[0], "status": "renamed"}
                       for path in pull["files"]]
            return 200, self._page(changed, query)
        if (found := match(r"/pulls/(\d+)/comments")) and get:
            number = int(found.group(1))
            listed = [c for c in self.comments.values() if c["number"] == number and c["kind"] == "review"]
            return 200, self._page([self._comment_json(c) for c in listed], query)

        # --- git ---
        if (found := match(r"/git/ref/heads/(.+)")) and get:
            branch = urllib.parse.unquote(found.group(1))
            if branch not in self.branches:
                return self._error(404, "Not Found")
            return 200, {"ref": f"refs/heads/{branch}", "object": {"sha": self.branches[branch]}}
        if (found := match(r"/branches/(.+)")) and get:
            branch = urllib.parse.unquote(found.group(1))
            if branch not in self.branches:
                return self._error(404, "Not Found")
            checks = self.protected.get(branch)
            return 200, {"name": branch, "commit": {"sha": self.branches[branch]},
                         "protected": checks is not None,
                         "protection": {"enabled": checks is not None, "required_status_checks": {
                             "contexts": [c["context"] for c in checks or []], "checks": checks or []}}}
        if (found := match(r"/rules/branches/(.+)")) and get:
            wanted = self.required.get(urllib.parse.unquote(found.group(1)))
            rules = [{"type": "required_status_checks", "parameters": {
                "required_status_checks": wanted}}] if wanted else []
            return 200, self._page(rules, query)
        if (found := match(r"/commits/([0-9a-f]+)")) and get:
            commit = self.commits.get(found.group(1))
            if not commit:
                return self._error(404, "Not Found")
            return 200, {"sha": found.group(1), "parents": [{"sha": p} for p in commit["parents"]],
                         "commit": {"message": commit["message"], "tree": {
                             "sha": sha("tree", json.dumps(commit["files"], sort_keys=True))}}}
        if (found := match(r"/commits/([0-9a-f]+)/check-runs")) and get:
            runs = [{"id": r["id"], "name": r["name"], "status": r["status"], "conclusion": r["conclusion"],
                     "head_sha": found.group(1), "app": {"id": r["app_id"]}}
                    for r in self.check_runs.get(found.group(1), [])]
            return 200, {"total_count": len(runs), "check_runs": self._page(runs, query)}
        if (found := match(r"/commits/([0-9a-f]+)/status")) and get:
            return 200, {"sha": found.group(1), "statuses": self.statuses.get(found.group(1), [])}
        if (found := match(r"/contents/(.+)")) and get:
            ref = query.get("ref") or self.default
            if ref not in self.commits and ref not in self.branches:
                return self._error(404, "No commit found for the ref")
            wanted = urllib.parse.unquote(found.group(1))
            text = self.files(ref).get(wanted)
            if text is None:
                below = {path[len(wanted) + 1:].split("/")[0]: "/" in path[len(wanted) + 1:]
                         for path in self.files(ref) if path.startswith(wanted + "/")}
                if not below:
                    return self._error(404, "Not Found")
                return 200, [{"name": name, "path": f"{wanted}/{name}", "type": "dir" if is_dir else "file"}
                             for name, is_dir in sorted(below.items())]
            return 200, {"type": "file", "encoding": "base64",
                         "content": base64.encodebytes(text.encode()).decode()}
        if (found := match(r"/tarball/([0-9a-f]+)")) and get:
            if found.group(1) not in self.commits:
                return self._error(404, "Not Found")
            return 302, {"location": f"{CODELOAD}/{self.org}/{self.name}/legacy.tar.gz/{found.group(1)}"}, {}
        if (found := match(r"/collaborators/([^/]+)/permission")) and get:
            held = self.permissions.get(urllib.parse.unquote(found.group(1)))
            if held is None:
                return 200, {"permission": "none", "user": {"id": 0}}
            return 200, {"permission": held[0], "user": {"id": held[1]}}

        if rest == "/git/blobs" and post:
            assert set(body) == {"content", "encoding"} and body["encoding"] == "base64"
            text = base64.b64decode(body["content"]).decode()
            self.blobs[sha("blob", text)] = text
            return 201, {"sha": sha("blob", text)}
        if rest == "/git/trees" and post:
            files = dict(self.trees[body["base_tree"]])
            for entry in body["tree"]:
                assert not entry["path"].startswith(".github/workflows/"), "a workflow file must never be written"
                if entry.get("sha") is None:
                    files.pop(entry["path"], None)
                else:
                    files[entry["path"]] = self.blobs[entry["sha"]]
            tree = sha("tree", json.dumps(files, sort_keys=True))
            self.trees[tree] = files
            return 201, {"sha": tree}
        if rest == "/git/commits" and post:
            assert set(body) == {"message", "tree", "parents"}, "no author or committer is given"
            commit = self._commit(self.trees[body["tree"]], body["parents"], body["message"], BOT)
            return 201, {"sha": commit}
        if rest == "/git/refs" and post:
            branch = body["ref"][len("refs/heads/"):]
            assert branch != self.default, "the default branch must never be written"
            if branch in self.branches:
                return self._error(422, "Reference already exists")
            assert body["sha"] in self.commits
            self.branches[branch] = body["sha"]
            return 201, {"ref": body["ref"], "object": {"sha": body["sha"]}}
        if (found := match(r"/git/refs/heads/(.+)")) and method == "PATCH":
            branch = urllib.parse.unquote(found.group(1))
            assert body.get("force") is False, "a branch must never be moved by force"
            assert branch != self.default, "the default branch must never be written"
            if self.branches[branch] not in self.commits[body["sha"]]["parents"]:
                return self._error(422, "Update is not a fast forward")
            self.branches[branch] = body["sha"]
            return 200, {"object": {"sha": body["sha"]}}

        raise AssertionError(f"The stand-in for GitHub does not know {method} {rest}")

    # --- parts ----------------------------------------------------------------

    def _page(self, items, query):
        size, page = int(query.get("per_page", 30)), int(query.get("page", 1))
        return items[(page - 1) * size:page * size]

    def _issue_json(self, issue):
        found = {"id": issue["id"], "number": issue["number"], "state": issue["state"],
                 "body": issue["body"], "type": issue["type"],
                 "html_url": f"https://github.com/{self.org}/{self.name}/issues/{issue['number']}"}
        if issue["pull"]:
            found["pull_request"] = {"url": f"{API}/repos/{self.org}/{self.name}/pulls/{issue['number']}"}
        return found

    def _comment_json(self, comment):
        anchor = "issuecomment-" if comment["kind"] == "issue" else "discussion_r"
        return {"id": comment["id"], "body": comment["body"], "user": dict(comment["user"]),
                "created_at": comment["created_at"], "updated_at": comment["updated_at"],
                "issue_url": f"{API}/repos/{self.org}/{self.name}/issues/{comment['number']}",
                "html_url": f"https://github.com/{self.org}/{self.name}/issues/{comment['number']}"
                            f"#{anchor}{comment['id']}"}

    def _pull_json(self, pull):
        return {"id": pull["id"], "number": pull["number"], "state": pull["state"],
                "merged": pull["merged"], "merged_at": "2026-12-01T00:00:00Z" if pull["merged"] else None,
                "merge_commit_sha": pull["merge_sha"],
                "html_url": f"https://github.com/{self.org}/{self.name}/pull/{pull['number']}",
                "user": {"login": pull["user"]},
                "head": {"ref": pull["head"], "sha": self.branches.get(pull["head"]),
                         "repo": {"id": pull["head_repo_id"]}},
                "base": {"ref": pull["base"], "repo": {"id": self.repo_id}},
                "requested_reviewers": [dict(person) for person in pull["reviewers"]]}

    def _tarball(self, commit):
        held = io.BytesIO()
        with tarfile.open(fileobj=held, mode="w:gz") as archive:
            for path, text in self.commits[commit]["files"].items():
                data = text.encode()
                info = tarfile.TarInfo(f"{self.org}-{self.name}-{commit[:7]}/{path}")
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
        return held.getvalue()


class Owners:
    """One GitHub with several repositories on it. What a call names decides which stand-in answers.

    A token is good only at the stand-in that gave it, so one used for another
    repository is refused, as GitHub would.
    """

    def __init__(self, *hubs):
        self.hubs = hubs

    def send(self, method, url, headers, body, timeout):
        for hub in self.hubs:
            slug = f"{hub.org}/{hub.name}"
            theirs = rf"/repos/{slug}(/|\?|$)|/app/installations/{hub.installation}/|/{slug}/legacy"
            if re.search(theirs, url, re.IGNORECASE):
                return hub.send(method, url, headers, body, timeout)
        return 404, {}, json.dumps({"message": ERROR_TEXT}).encode()


class MemoryTable:
    """The workflow's table, held in memory. It keeps the rules of the real one's conditions."""

    def __init__(self):
        self.items = {}
        self.writes = 0

    def get(self, pk, sk):
        found = self.items.get((pk, sk))
        return json.loads(found) if found else None

    def put(self, item, expect=None):
        from common.spec_implementation.state import Conflict
        held = self.get(item["pk"], item["sk"])
        if expect == "absent" and held is not None:
            raise Conflict()
        if isinstance(expect, int) and (held or {}).get("version") != expect:
            raise Conflict()
        self.items[(item["pk"], item["sk"])] = json.dumps(item)
        self.writes += 1

    def delete(self, pk, sk):
        self.items.pop((pk, sk), None)

    def query(self, pk, prefix):
        return [json.loads(text) for (held, sk), text in sorted(self.items.items())
                if held == pk and sk.startswith(prefix)]

    def due(self, before, limit, cursor=None):
        found = sorted((item["due_at"], item["pk"]) for item in map(json.loads, self.items.values())
                       if item.get("due_at") is not None and item["due_at"] <= before
                       and (cursor is None or (item["due_at"], item["pk"]) > tuple(cursor)))
        page = found[:limit]
        runs = [self.get(pk, "run") for _, pk in page]
        return runs, (list(page[-1]) if len(found) > limit else None)


class Notices:
    """What the requester was told outside a reply: (reply context, what, detail)."""

    def __init__(self):
        self.sent = []
        self.failing = False

    def __call__(self, reply_context, code, detail):
        from common.spec_implementation.notices import DELIVERED, UNDELIVERED, Outcome
        if self.failing:
            return Outcome(UNDELIVERED, "channel_not_found")
        self.sent.append((reply_context, code, dict(detail)))
        return Outcome(DELIVERED, receipt={"channel": reply_context.get("channel"), "ts": f"{len(self.sent)}.1"})

    def codes(self):
        return [code for _, code, _ in self.sent]


class FakeRunner:
    """An attempt and, in it, the target repository's skill, played from a script.

    It stands where the agent's executor does. A job is handed to it, as the
    real one is given it to run apart from everything else. `step` makes it do
    the next thing its script says, through the exchange, exactly as the real
    attempt would. What it ran is kept in `invoked`.
    """

    def __init__(self, github, workflow_of):
        self.github = github
        self._workflow = workflow_of
        self.launched = []   # job IDs, in the order attempts were started
        self.archives = []   # the checkout each was given
        self.invoked = []    # {"command", "mode", "branch", "checkout", "scope"}
        self.acks = []
        self.script = []
        self.checked = 0           # how often it was asked whether it can keep an attempt apart
        self.cannot = None         # why it cannot, when it cannot
        self.busy = False          # whether it is at work on another attempt
        self.refuse_launch = False
        self.dead = False          # whether the attempt is gone without a word: its lease is no longer renewed
        self.skill_present = None  # None: as the checkout has it
        self._held = None          # the job as the attempt last had it

    # --- as the workflow sees it ---

    def free(self):
        return not self.busy

    def check(self):
        from common.spec_implementation import Blocked
        self.checked += 1
        if self.cannot:
            raise Blocked("isolation", self.cannot)

    def start(self, run, job, archive):
        assert not self.busy and self.checked, "an attempt is started only where it can be kept apart"
        if self.refuse_launch:
            return False
        self.launched.append(job["job_id"])
        self.archives.append(archive)
        self.dead = False
        self.beat()
        return True

    def beat(self):
        """Renew the attempt's lease, as the executor does for as long as it lives and is waited for."""
        store = self._workflow().store
        run = store.load(self.github.repo_id, SPEC_DIR)
        if self.launched and not self.dead and run and run.job and not run.job.get("finished") \
                and run.job["job_id"] == self.launched[-1] and run.job["expires_at"] > store.clock():
            store.keep_alive(run, self.launched[-1])

    # --- as a test plays it ---

    def ask(self, what, body=None, job_id=None):
        from common.spec_implementation.exchange import Exchange
        return Exchange(self._workflow(), self.github.repo_id, SPEC_DIR, job_id or self.launched[-1]).ask(what, body)

    def will(self, *steps):
        self.script.extend(steps)
        return self

    def job(self):
        answer = self.ask("job")
        assert taken(answer), answer
        self._held = answer["job"]
        return self._held

    def invoke(self):
        """Take the job and start the skill, as an attempt does before any work."""
        job = self.job()
        files = self.github.commits[job["checkout_sha"]]["files"]
        present = SKILL_PATH in files if self.skill_present is None else self.skill_present
        if not present:
            return self._result(job, {"status": "blocked", "invocation": None,
                                      "blocker": {"step": "invoke", "reason": "skill_missing"}})
        invocation = {"command": job["command"], "skill_path": SKILL_PATH,
                      "skill_digest": hashlib.sha256(files[SKILL_PATH].encode()).hexdigest(),
                      "invoked": True}
        self.invoked.append({"command": job["command"], "mode": job["mode"], "branch": job["branch"],
                             "checkout": job["checkout_sha"], "scope": job.get("scope")})
        return self.ask("invoked", {"invocation": invocation})

    def step(self):
        """Do the next thing the script says. Return the answer.

        An attempt that has its job goes on reporting for it, whether or not
        that job would still be handed out.
        """
        answer = self.ask("job")
        if taken(answer):
            self._held = answer["job"]
        return self._result(self._held, self.script.pop(0))

    def _result(self, job, step):
        files = self.github.commits[job["checkout_sha"]]["files"]
        result = {"version": 1, "job_id": job["job_id"], "run_id": job["run_id"],
                  "generation": job["generation"], "lease_epoch": job["lease_epoch"],
                  "status": step["status"], "task_ids": step.get("task_ids", []),
                  "reference": step.get("reference", job.get("scope", {}).get("reference")),
                  "expected_parent": step.get("expected_parent", self._parent(job)),
                  "validation": step.get("validation"), "blocker": step.get("blocker"),
                  "invocation": step.get("invocation", {
                      "command": job["command"], "skill_path": SKILL_PATH, "invoked": True,
                      "skill_digest": hashlib.sha256(files.get(SKILL_PATH, "").encode()).hexdigest()})}
        if step.get("changes") is not None:
            result["changes"] = artifact(step["changes"]).decode()
        result.update(step.get("override", {}))
        answer = self.ask("result", result, step.get("job_id"))
        if answer.get("ack"):
            self.acks.append(answer["ack"])
        return answer

    def _parent(self, job):
        last = self.acks[-1] if self.acks else {}
        return last["sha"] if last.get("job_id") == job["job_id"] and last.get("sha") else job["expected_parent"]


def taken(answer):
    """Say whether the exchange took what an attempt told it."""
    return "error" not in answer


def artifact(changes):
    """Return proposed changes as an attempt hands them over: {path: text, or None to remove}."""
    entries = [{"path": path, "delete": True} if text is None else
               {"path": path, "content": base64.b64encode(text.encode()).decode()}
               for path, text in sorted(changes.items())]
    return json.dumps({"version": 1, "changes": entries}, sort_keys=True).encode()


def checkpoint(task_ids, changes, **more):
    return {"status": "checkpoint", "task_ids": list(task_ids), "changes": changes,
            "validation": {"passed": True}, **more}


def complete(**more):
    return {"status": "validated_complete", "validation": {"passed": True}, **more}


def blocked(step, reason, **more):
    return {"status": "blocked", "blocker": {"step": step, "reason": reason}, **more}


# --- fixtures -----------------------------------------------------------------


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def github(clock):
    """A repository as a finished Plan phase leaves it: the spec and its tasks on main, a typed
    issue that names the spec, and a merged pull request from the spec's plan branch."""
    hub = planned(FakeGitHub(clock))
    yield hub
    hub.check_rules()


def planned(hub):
    """Arrange a repository as a finished Plan phase leaves it."""
    hub.push("main", {
        f"{SPEC_DIR}/spec.md": f"# Checkout flow\n\nRelated Issue: #{ISSUE}\n",
        f"{SPEC_DIR}/tasks.md": TASKS,
        SKILL_PATH: SKILL,
        "src/cart.py": "TOTAL = 0\n",
    }, message="plan")
    hub.add_issue(ISSUE, body=f"Build the checkout.\n\nSpec: {SPEC_DIR}\n\n"
                              f"Plan: https://github.com/{hub.org}/{hub.name}/pull/{PLAN_PULL}\n")
    hub.add_pull(PLAN_PULL, head=f"plan/{SPEC}", merged=True,
                 files=[f"{SPEC_DIR}/plan.md", f"{SPEC_DIR}/tasks.md", "mkdocs.yml"])
    hub.allow(REQUESTER, "read")
    hub.allow(WRITER, "write")
    return hub


@pytest.fixture
def table():
    return MemoryTable()


@pytest.fixture
def notices():
    return Notices()


@pytest.fixture
def app(github, clock):
    """The workflow's own app, calling the stand-in."""
    from fake_github import FakeSecrets, key_pem
    from common.spec_implementation import github as transport

    return transport.ImplementationApp(
        client_id="Iv23liIMPLEMENT", secret_id="arn:secret", secrets=FakeSecrets(key_pem()),
        send=github.send, clock=clock, sleep=clock.sleep)


@pytest.fixture
def workflow(github, app, clock, table, notices):
    """The coordinator, wired to the stand-ins. `workflow.runner` plays the attempts."""
    from common.spec_implementation import state
    from common.spec_implementation.start import Workflow

    store = state.Store(table, clock)
    runner = FakeRunner(github, lambda: wired)
    wired = Workflow(store=store, app=app, executor=runner, notify=notices, clock=clock)
    wired.runner = runner
    return wired


@pytest.fixture
def tick(workflow):
    """One firing of the scheduled rule: the dispatcher advances the runs that are due.

    An attempt under way has gone on renewing its lease until then, unless it is dead.
    """
    from common.spec_implementation import dispatch
    dispatch.connect()

    def fire():
        workflow.runner.beat()
        return dispatch.tick(workflow)
    return fire


@pytest.fixture
def requester():
    from common.spec_implementation.identity import Requester
    return Requester(principal="slack:T1:U1",
                     reply_context={"kind": "slack", "channel": "C1", "thread": "111.222"})


@pytest.fixture
def other_requester():
    from common.spec_implementation.identity import Requester
    return Requester(principal="slack:T1:U2",
                     reply_context={"kind": "slack", "channel": "C1", "thread": "111.333"})


@pytest.fixture
def begun(workflow, requester, tick):
    """A run whose runner has started the repository's command and published nothing yet."""
    assert work_on(workflow, requester).code == "queued"
    tick()
    assert taken(workflow.runner.invoke())
    return workflow.runner


@pytest.fixture
def opened(workflow, begun, github):
    """A run whose work is all pushed and whose pull request is open. Its checks are still to be followed."""
    answers = send(begun, first_group(), second_group(), complete())
    assert taken(answers[-1]) and len(github.open_pulls()) == 1
    return begun


@pytest.fixture
def look(tick, clock):
    """Let the time to the next look pass, and have the scheduled function look."""
    def later(seconds=301):
        clock.advance(seconds)
        return tick()
    return later


def work_on(workflow, requester, number=ISSUE, slug=SLUG):
    """Ask for the work on one issue, as the workflow is asked: with the values, and no message to read."""
    from common.spec_implementation.resolve import Request
    owner, repo = slug.split("/")
    return workflow.request(Request(owner, repo, issue_number=number), requester)


def go_on(workflow, requester, number=ISSUE, slug=SLUG):
    """Say yes to the question about the work on one issue that stopped."""
    from common.spec_implementation.resolve import Request
    owner, repo = slug.split("/")
    return workflow.resume(Request(owner, repo, issue_number=number), requester)


def waiting(workflow, requester):
    """What is waiting for a person's answer: (repository, issue, spec, kind, where it was asked)."""
    return [(item["repository"], item["issue_number"], item["spec_dir"], item["kind"], item["reply_context"])
            for item, _ in workflow.store.waiting(requester.principal)]


def restarted(workflow):
    """The same deployment after its processes were replaced: nothing is kept but the table and GitHub."""
    from common.spec_implementation import state
    from common.spec_implementation.start import Workflow
    again = Workflow(store=state.Store(workflow.store.table, workflow.clock), app=workflow.app,
                     executor=workflow.executor, notify=workflow.notify, clock=workflow.clock)
    again.runner = workflow.runner
    return again


def the_run(workflow):
    """The run of the repository's one spec, as it is stored now."""
    return workflow.store.load(1001, SPEC_DIR)


def head_of(github):
    return github.branches[BRANCH]


def marks(github, workflow, kind):
    """The app's comments on the issue that carry one kind of milestone, whatever commit they are for."""
    mark = f"<!-- sdd-implement:{the_run(workflow).run_id}:{kind}"
    return [comment for comment in github.issue_comments(ISSUE) if mark in comment["body"]]


def kinds(github, workflow):
    """The kinds of the app's milestone comments on the issue, in the order they were posted."""
    run_id, found = the_run(workflow).run_id, []
    for comment in sorted(github.issue_comments(ISSUE), key=lambda comment: comment["id"]):
        found.append(comment["body"].rsplit(f"sdd-implement:{run_id}:", 1)[1].split(" -->")[0].split(":")[0])
    return found


def correct(runner, **more):
    """Have the runner of the job in hand start the command and hand over one correction."""
    assert taken(runner.invoke())
    return send(runner, correction(**more))[0]


def correction(changes=None, **more):
    """A correction as the command reports it: one unit of changes, for no task."""
    return complete(changes=changes or {"src/cart.py": "TOTAL = 2\n"}, **more)


def send(runner, *steps):
    """Have the attempt report each step in turn. Return the answers."""
    runner.will(*steps)
    return [runner.step() for _ in steps]


def marked(*done, text=TASKS):
    """The spec's tasks, with some of them marked as done."""
    for task in done:
        text = text.replace(f"- [ ] {task} ", f"- [X] {task} ")
    return text


def first_group(**more):
    """The first task group as the command reports it: its change, and the task marked done."""
    return checkpoint(["T001"], {"src/cart.py": "TOTAL = 1\n", TASKS_MD: marked("T001")}, **more)


def second_group(**more):
    return checkpoint(["T002", "T003"], {"src/receipt.py": "RECEIPT = True\n", "README.md": "# A shop, documented\n",
                                         TASKS_MD: marked("T001", "T002", "T003")}, **more)


ISSUE_URL = f"https://github.com/{SLUG}/issues/{ISSUE}"
ISSUE_REQUEST = f"sdd-implement {ISSUE_URL}"
WORK_REQUEST = f"Please work on {ISSUE_URL}"
SHORT_REQUEST = f"Please work on {SLUG}#{ISSUE}"
# How a spec was once asked for by name. It assigns nothing now (spec 004), and is kept to prove it.
SPEC_REQUEST = f"sdd-implement {SLUG}:{SPEC_DIR}"
RESUME = f"Resume the existing implementation for {SLUG}:{SPEC_DIR}"
