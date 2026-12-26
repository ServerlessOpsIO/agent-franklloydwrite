"""From what was asked for to one spec and one issue, or to a reason why not.

A request for new work names one GitHub issue, and nothing else is taken as
its target. It begins with `Please work on` or with `sdd-implement`, and the
issue is found in the rest of the message, written in any of these ways:

- a link Slack made, `<https://github.com/<owner>/<repo>/issues/<n>|shown>`.
  Where it points is what counts. What it shows is never read, whatever it
  looks like, and a link to anything but an issue names nothing;
- the address itself, bare, or between angle brackets as `<...>` or as
  `&lt;...&gt;`;
- `<owner>/<repo>#<n>`, standing alone.

The message is read here and nowhere else, and nothing is fetched to read it.
The same issue written twice is one issue. No issue, and more than one, are
each said so before any repository is looked at (Missing, Ambiguous). A spec's
path in the message is not a target and changes nothing.

The spec is then found from what is on record. There are four sources, and
all of them are always looked at:

- an issue names a spec by its path, `specs/<name>`, in its text or in a
  comment on it, as text or as a link into the same repository;
- a spec names an issue on a `Related Issue:` line in its spec.md;
- a spec's catalog-info.yaml names an issue in the annotation
  `serverlessops.io/spec-issue`. A file that makes no sense names none;
- a pull request the issue links to, merged into `main` from one of the
  repository's own `spec/` or `plan/` branches, changed the spec's directory.
  Other pull requests may properly touch several specs and are not used.

One is enough. Two that disagree are a conflict, and the workflow stops: it
never picks one. A spec that more than one issue is tied to is a conflict
too, for which the pull requests of other issues are not looked at. A number
or a name that is only mentioned, a similar title, and a link to another
repository establish nothing.

Finding what refers to a spec means reading every issue and every issue
comment of the repository, and what every spec says. If any of that cannot be
read to the end, nothing is established (Unresolved "unavailable"): part of a
list would pass for all of it. If the app may not read it, that is said as
what it is (Unresolved "denied"), and not as something that is missing.

Everything is read in the selected repository, on `main`, at one commit that
is pinned first.

A confirmation (see RESUME_FORM) names the spec of a run
that already exists. That is the one place a spec is still written by a
person, and it starts no new work.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import yaml

from common.spec_implementation import COMMAND
from common.spec_implementation.github import Denied, Unavailable
from common.spec_implementation.journal import MARK

MAIN = "main"
SPECS = "specs"
MAX_SPECS = 300
MAX_ISSUE = 9_999_999_999
CATALOG_ISSUE = "serverlessops.io/spec-issue"
PROCESS_BRANCHES = ("spec/", "plan/")  # where a spec and its Plan are written, one spec at a time

# The places a spec is found in, in the order they are told in.
ISSUE_TEXT, RELATED_ISSUE, CATALOG, PULL_REQUEST = "issue", "related_issue", "catalog", "pull_request"
EXISTING = "existing"  # no place to find it in: the spec of work that is to go on, which must be the same one

_OWNER = r"[A-Za-z0-9][A-Za-z0-9-]{0,38}"
_REPO = r"[A-Za-z0-9._-]{1,100}"
_SPEC = r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}"
_TARGET = rf"({_OWNER})/({_REPO}):{SPECS}/({_SPEC})"

# How a request for new work begins. The phrase is read in any case; the command as it always was.
_INTENT = re.compile(rf"(?:{COMMAND}|(?i:please\s+work\s+on))(?=\s|$)")

# An issue's address, whole: https, github.com and nothing else as the host, the issue's path with
# at most one slash after it, and a query or a fragment that are not looked at.
_ISSUE_URL = re.compile(
    rf"(?i:https://github\.com)/({_OWNER})/({_REPO})/issues/([1-9]\d{{0,9}})/?(?:[?#].*)?", re.DOTALL)
# Each way a reference may be written, tried in this order at each place in the text. Whatever
# one of them matches is used up whole: nothing inside a link or an address is read again.
_SPAN = re.compile(
    r"<(?P<dest>[^<>|\s]+)(?:\|(?P<label>[^<>]*))?>"
    r"|&lt;(?P<edest>(?:(?!&lt;|&gt;)[^<>|\s])+)(?:\|(?P<elabel>(?:(?!&lt;|&gt;)[^<>])*))?&gt;"
    r"|(?P<url>[A-Za-z][A-Za-z0-9+.-]*://[^\s<>]+)"
    rf"|(?<![\w./:@#-])(?P<owner>{_OWNER})/(?P<repo>{_REPO})#(?P<number>[1-9]\d{{0,9}})(?![\w/#@-])")
# What may end a sentence after a bare address, and is then not part of it.
_CLOSING = ".,;:!?)]}'\""
# The instruction that is consent. Anything else is not.
RESUME_FORM = re.compile(rf"^resume the existing implementation for `?{_TARGET}`?\.?$", re.IGNORECASE)

# A link as Slack writes it: <https://...> or <https://...|shown>.
_SLACK_LINK = re.compile(r"<(https?://[^>|\s]+)(?:\|[^>]*)?>")

# A spec's path in text: specs/<name>, not as the tail of some other path.
_PATH = re.compile(rf"(?<![A-Za-z0-9_./:@-]){SPECS}/({_SPEC})")
_LINK = re.compile(rf"https://github\.com/({_OWNER})/({_REPO})/(?:tree|blob)/[^/\s]+/{SPECS}/({_SPEC})")
_ANY_LINK = re.compile(r"https?://\S+")
_PULL_LINK = re.compile(rf"https://github\.com/({_OWNER})/({_REPO})/pull/([1-9]\d{{0,9}})(?![\d])")
_RELATED = re.compile(r"^[\s>*_-]*related issue[*_\s]*:[*_\s]*(.+)$", re.IGNORECASE | re.MULTILINE)
_ISSUE_LINK = re.compile(rf"https://github\.com/({_OWNER})/({_REPO})/issues/([1-9]\d{{0,9}})(?![\d/])")
_LOCAL = re.compile(r"(?<![\w/])#([1-9]\d{0,9})(?!\w)")
_CATALOG_NUMBER = re.compile(r"#?([1-9]\d{0,9})")
_IN_SPEC = re.compile(rf"{SPECS}/([^/]+)/.")
_SEGMENT = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class Invalid(Exception):
    """What was written is not a request for one issue."""


class Missing(Invalid):
    """A request that names no issue."""


class Ambiguous(Invalid):
    """A request that names more than one issue."""


@dataclass(frozen=True)
class Candidate:
    """An issue a message names. Not yet known to exist, to be an issue, or to be readable."""

    owner: str
    repo: str
    number: int

    @property
    def key(self):
        """What two references to the same issue have in common, however they are spelled."""
        return (self.owner.lower(), self.repo.lower(), self.number)


@dataclass(frozen=True)
class Span:
    """One reference as it was written: where, in which way, and the issue it names, if any.

    destination is where a link or an address points, and label what a link
    shows. A label is kept only to say that it was there: it is never read.
    """

    start: int
    end: int
    representation: str               # labeled_link, wrapped_url, bare_url or shorthand
    destination: Optional[str] = None
    label: Optional[str] = None
    candidate: Optional[Candidate] = None


class Unresolved(Exception):
    """The spec, the issue or the issue's type cannot be established. The reason is one fixed word."""

    def __init__(self, reason, **detail):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class Request:
    owner: str
    repo: str
    issue_number: Optional[int] = None
    spec_dir: Optional[str] = None

    @property
    def slug(self):
        return f"{self.owner}/{self.repo}"


@dataclass
class RepositorySpec:
    repository_id: int
    repository_slug: str
    spec_dir: str
    basename: str
    main_sha: str
    related_issue: int
    task_file_evidence: Optional[str] = None       # pass, fail or unavailable, once it has been looked for
    planned_task_ids: List[str] = field(default_factory=list)


@dataclass
class RelatedIssue:
    repository_id: int
    issue_id: int
    issue_number: int
    issue_url: str
    native_type: str
    normalized_type: str
    spec_references: List[str] = field(default_factory=list)
    linked_pr_ids: List[int] = field(default_factory=list)  # candidates only: each is checked, none is believed
    linked_pulls: List[Dict[str, Any]] = field(default_factory=list)  # those of them that are there, as GitHub has them


@dataclass
class Target:
    spec: RepositorySpec
    issue: RelatedIssue


def named(owner, repo, issue_number):
    """Return the Request for one issue, or raise Invalid when no issue could be called that."""
    if not (isinstance(owner, str) and re.fullmatch(_OWNER, owner)
            and isinstance(repo, str) and re.fullmatch(_REPO, repo) and repo not in (".", "..")
            and type(issue_number) is int and 1 <= issue_number <= MAX_ISSUE):
        raise Invalid()
    return Request(owner, repo, issue_number=issue_number)


# --- reading what was written -------------------------------------------------


def plain(text):
    """Return a message with Slack's link markup undone and its outer space removed."""
    return _SLACK_LINK.sub(r"\1", text or "").strip()


def assignment(text):
    """Return what follows the introducer of a request for new work, or None for any other message."""
    said = (text or "").strip()
    found = _INTENT.match(said)
    return said[found.end():].strip() if found else None


def is_request(text):
    """Say whether a message is addressed to this workflow as a request, well formed or not."""
    return assignment(text) is not None


def _issue(owner, repo, number):
    return None if repo in (".", "..") else Candidate(owner, repo, int(number))


def _addressed(url):
    """Return the issue an address is of, or None. The address is taken whole or not at all."""
    found = _ISSUE_URL.fullmatch(url)
    return _issue(*found.groups()) if found else None


def spans(body):
    """Return every reference in a request's body, in the order written."""
    body, found = body or "", []
    for match in _SPAN.finditer(body):
        start, end = match.span()
        if match.group("owner"):
            found.append(Span(start, end, "shorthand", candidate=_issue(*match.group("owner", "repo", "number"))))
        elif match.group("url"):
            url = match.group("url").rstrip(_CLOSING)
            found.append(Span(start, start + len(url), "bare_url", url, candidate=_addressed(url)))
        else:
            wrapped = match.group("dest") is not None
            destination = match.group("dest" if wrapped else "edest")
            label = match.group("label" if wrapped else "elabel")
            found.append(Span(start, end, "wrapped_url" if label is None else "labeled_link", destination, label,
                              _addressed(destination)))
    return found


def candidates(body):
    """Return the distinct issues a request's body names, each as it was first written."""
    found = {}
    for span in spans(body):
        if span.candidate is not None:
            found.setdefault(span.candidate.key, span.candidate)
    return list(found.values())


def parse(text):
    """Return the Request a message makes, for the one issue it names.

    Raises Missing when it names none and Ambiguous when it names more than
    one; Invalid when the message is no request at all.
    """
    body = assignment(text)
    if body is None:
        raise Invalid()
    found = candidates(body)
    if not found:
        raise Missing()
    if len(found) > 1:
        raise Ambiguous()
    return Request(found[0].owner, found[0].repo, issue_number=found[0].number)


def confirmation(text):
    """Return the Request a message confirms, when it is exactly that, else None."""
    found = RESUME_FORM.match(" ".join(plain(text).split()))
    if found and found.group(2) not in (".", ".."):
        return Request(found.group(1), found.group(2), spec_dir=f"{SPECS}/{found.group(3)}")
    return None


# --- references ---------------------------------------------------------------


def _same(owner, repo, slug):
    return f"{owner}/{repo}".lower() == slug.lower()


def spec_references(text, slug):
    """Return the spec names a text refers to explicitly, in this repository."""
    text = text or ""
    found = {match.group(3).rstrip(".") for match in _LINK.finditer(text)
             if _same(match.group(1), match.group(2), slug)}
    # Paths are looked for outside links: a link to another repository has a path in it too.
    found.update(match.group(1).rstrip(".") for match in _PATH.finditer(_ANY_LINK.sub(" ", text)))
    return found


def issue_reference(spec_text, slug):
    """Return the issue numbers a spec.md names on its Related Issue lines."""
    found = set()
    for line in _RELATED.finditer(spec_text or ""):
        said = line.group(1)
        linked = [m for m in _ISSUE_LINK.finditer(said)]
        found.update(int(m.group(3)) for m in linked if _same(m.group(1), m.group(2), slug))
        found.update(int(m.group(1)) for m in _LOCAL.finditer(_ANY_LINK.sub(" ", said)))
    return found


def catalog_issue(text):
    """Return the issue numbers a spec's catalog file names: one, or none when it names none or makes no sense."""
    try:
        value = yaml.safe_load(text or "")["metadata"]["annotations"][CATALOG_ISSUE]
    except Exception:  # whatever is wrong with the file, it names no issue
        return set()
    found = _CATALOG_NUMBER.fullmatch(str(value).strip()) if type(value) in (int, str) else None
    return {int(found.group(1))} if found else set()


def specs_changed(paths):
    """Return the names of the specs whose directories hold any of these paths."""
    return {found.group(1) for found in map(_IN_SPEC.match, paths) if found}


def pull_references(text, slug):
    """Return the numbers of this repository's pull requests a text links to."""
    return {int(m.group(3)) for m in _PULL_LINK.finditer(text or "") if _same(m.group(1), m.group(2), slug)}


def normalize_type(name):
    """Return an issue type's name as a branch's first part, or None when it makes none."""
    segment = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return segment if _SEGMENT.match(segment) else None


def _number_of(comment):
    found = re.search(r"/issues/(\d+)$", comment.get("issue_url") or "")
    return int(found.group(1)) if found else None


def _own(comment):
    """Say whether a comment is one of the workflow's own milestones, which establish nothing."""
    return f"<!-- {MARK}:" in (comment.get("body") or "")


# --- resolving ----------------------------------------------------------------


def unread(unavailable):
    """Return the Unresolved for something that could not be read: for now, or because the app may not."""
    return Unresolved("denied" if isinstance(unavailable, Denied) else "unavailable", why=unavailable.reason)


def resolve(hub, request):
    """Return the Target a request is for, or raise Unresolved."""
    try:
        return _resolve(hub, request)
    except Unavailable as unavailable:
        raise unread(unavailable) from None


def _linked(hub, about, number, texts):
    """Return the numbers of the pull requests an issue points at: by a link in its text, or by GitHub's own record."""
    linked = set().union(*(pull_references(text, about["slug"]) for text in texts))
    for event in hub.timeline(number):
        source = (event.get("source") or {}).get("issue") or {}
        if event.get("event") == "cross-referenced" and source.get("pull_request") \
                and (source.get("repository") or {}).get("id") == about["id"]:
            linked.add(source["number"])
        if event.get("event") == "connected" and isinstance((event.get("subject") or {}).get("number"), int):
            linked.add(event["subject"]["number"])
    return sorted(linked)


def _of_the_process(pull, repository_id):
    """Say whether a pull request wrote a spec or its Plan: merged into main from such a branch of the repository."""
    head, base = pull.get("head") or {}, pull.get("base") or {}
    return bool(pull.get("merged")) and base.get("ref") == MAIN \
        and (head.get("repo") or {}).get("id") == (base.get("repo") or {}).get("id") == repository_id \
        and str(head.get("ref") or "").startswith(PROCESS_BRANCHES)


def _resolve(hub, request):
    about = hub.about()
    slug = about["slug"]
    main_sha = hub.settled(hub.branch_head(MAIN))
    if main_sha is None:
        raise Unresolved("no_main")

    # Everything that could refer to anything, read to the end, once.
    issues = {issue["number"]: issue for issue in hub.issues()}
    said = {number: [issue.get("body") or ""] for number, issue in issues.items()}
    for comment in hub.all_issue_comments():
        number = _number_of(comment)
        if number in said and not _own(comment):
            said[number].append(comment.get("body") or "")
    names_by_issue = {number: set().union(*(spec_references(text, slug) for text in texts))
                      for number, texts in said.items()}

    names = hub.settled(hub.directory(SPECS, main_sha)) or []
    if len(names) > MAX_SPECS:
        raise Unresolved("unavailable", why="too_many_specs")
    declared, catalogued = {}, {}
    for name in names:
        text = hub.settled(hub.file(f"{SPECS}/{name}/spec.md", main_sha))
        if text is not None:
            declared[name] = issue_reference(text, slug)
            catalogued[name] = catalog_issue(hub.settled(hub.file(f"{SPECS}/{name}/catalog-info.yaml", main_sha)))

    def issues_of(name):
        """The issues a spec is tied to. The pull requests of every issue are not looked at for this."""
        return {n for n, referred in names_by_issue.items() if name in referred} \
            | declared.get(name, set()) | catalogued.get(name, set())

    # Which issue is meant.
    if request.issue_number is not None:
        number = request.issue_number
        if number not in issues:
            # It was opened a moment ago and is not in the list now. Why is not known, and it is
            # not asked for again: nothing is said about whether it exists.
            raise Unresolved("issue_not_opened", issue=number)
    else:
        name = request.spec_dir[len(SPECS) + 1:]
        if name not in declared:
            raise Unresolved("spec_not_found", spec=request.spec_dir)
        candidates = issues_of(name)
        if not candidates:
            raise Unresolved("no_related_issue", spec=request.spec_dir)
        if len(candidates) > 1:
            raise Unresolved("conflicting_issues", spec=request.spec_dir, issues=sorted(candidates))
        number = next(iter(candidates))
        if number not in issues:
            raise Unresolved("not_an_issue" if hub.settled(hub.issue(number)) is not None else
                             "issue_not_found", issue=number)

    # Which spec it is for. The pull requests are read once, for this and for the check of the Plan.
    linked = _linked(hub, about, number, said[number])
    pulls = [pull for pull in (hub.settled(hub.pull(linked_number)) for linked_number in linked) if pull is not None]
    found = {ISSUE_TEXT: names_by_issue[number],
             RELATED_ISSUE: {other for other, numbers in declared.items() if number in numbers},
             CATALOG: {other for other, numbers in catalogued.items() if number in numbers},
             PULL_REQUEST: set().union(*(specs_changed(hub.pull_files(pull["number"])) for pull in pulls
                                         if _of_the_process(pull, about["id"])))}
    candidates = set().union(*found.values())
    if not candidates:
        raise Unresolved("no_spec_reference", issue=number)
    if request.issue_number is not None and request.spec_dir is not None:
        found[EXISTING] = {request.spec_dir[len(SPECS) + 1:]}
        candidates |= found[EXISTING]
    if len(candidates) > 1:
        raise Unresolved("conflicting_specs", issue=number, specs=sorted(candidates), sources={
            name: [source for source in found if name in found[source]] for name in sorted(candidates)})
    name = next(iter(candidates))
    if name not in declared:
        raise Unresolved("spec_not_found", spec=f"{SPECS}/{name}")

    # The other direction must agree: one issue for the spec.
    others = issues_of(name) - {number}
    if others:
        raise Unresolved("conflicting_issues", spec=f"{SPECS}/{name}", issues=sorted(others | {number}))

    issue = issues[number]
    native = (issue.get("type") or {}).get("name") if isinstance(issue.get("type"), dict) else None
    if not native:
        raise Unresolved("no_issue_type", issue=number)
    segment = normalize_type(native)
    if segment is None:
        raise Unresolved("invalid_issue_type", issue=number)

    spec_dir = f"{SPECS}/{name}"
    return Target(
        spec=RepositorySpec(repository_id=about["id"], repository_slug=slug, spec_dir=spec_dir, basename=name,
                            main_sha=main_sha, related_issue=number),
        issue=RelatedIssue(repository_id=about["id"], issue_id=issue["id"], issue_number=number,
                           issue_url=issue.get("html_url") or f"https://github.com/{slug}/issues/{number}",
                           native_type=native, normalized_type=segment,
                           spec_references=[spec_dir], linked_pr_ids=linked, linked_pulls=pulls))
