"""From what was asked for to one spec and one issue, or to a reason why not.

A request names an issue or a spec directory, in one of two exact forms. The
other half is found from explicit references, and both directions are always
looked at:

- an issue names a spec by its path, `specs/<name>`, in its text or in a
  comment on it, as text or as a link into the same repository;
- a spec names an issue on a `Related Issue:` line in its spec.md.

One reference in either direction is enough. Two that disagree are a
conflict, and the workflow stops: it never picks one. A number or a name that
is only mentioned, a similar title, and a link to another repository
establish nothing.

Finding what refers to a spec means reading every issue and every issue
comment of the repository, and every spec's spec.md. If any of that cannot be
read to the end, nothing is established (Unresolved "unavailable"): part of a
list would pass for all of it.

Everything is read in the selected repository, on `main`, at one commit that
is pinned first. A ref in what the person wrote is not a form and is refused.
"""

import re
from dataclasses import dataclass, field
from typing import List, Optional

from common.spec_implementation import COMMAND
from common.spec_implementation.github import Unavailable
from common.spec_implementation.journal import MARK

MAIN = "main"
SPECS = "specs"
MAX_SPECS = 300

_OWNER = r"[A-Za-z0-9][A-Za-z0-9-]{0,38}"
_REPO = r"[A-Za-z0-9._-]{1,100}"
_SPEC = r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}"
_TARGET = rf"({_OWNER})/({_REPO}):{SPECS}/({_SPEC})"

ISSUE_FORM = re.compile(rf"^{COMMAND}\s+https://github\.com/({_OWNER})/({_REPO})/issues/([1-9]\d{{0,9}})$")
SPEC_FORM = re.compile(rf"^{COMMAND}\s+{_TARGET}$")
# The two instructions that are consent. Anything else is not.
OVERRIDE_FORM = re.compile(rf"^proceed with `?{_TARGET}`? despite the unverified plan\.?$", re.IGNORECASE)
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
_SEGMENT = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class Invalid(Exception):
    """What was written is not one of the request's two forms."""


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


@dataclass
class Target:
    spec: RepositorySpec
    issue: RelatedIssue


# --- reading what was written -------------------------------------------------


def plain(text):
    """Return a message with Slack's link markup undone and its outer space removed."""
    return _SLACK_LINK.sub(r"\1", text or "").strip()


def is_request(text):
    """Say whether a message is addressed to this workflow, well formed or not."""
    return bool(re.match(rf"^{COMMAND}(\s|$)", plain(text)))


def parse(text):
    """Return the Request a message makes, or raise Invalid."""
    said = plain(text)
    found = ISSUE_FORM.match(said)
    if found and found.group(2) not in (".", ".."):
        return Request(found.group(1), found.group(2), issue_number=int(found.group(3)))
    found = SPEC_FORM.match(said)
    if found and found.group(2) not in (".", ".."):
        return Request(found.group(1), found.group(2), spec_dir=f"{SPECS}/{found.group(3)}")
    raise Invalid()


def confirmation(text):
    """Return (which consent, the Request it is for) when a message is exactly one, else None."""
    said = " ".join(plain(text).split())
    for kind, form in (("override", OVERRIDE_FORM), ("resume", RESUME_FORM)):
        found = form.match(said)
        if found and found.group(2) not in (".", ".."):
            return kind, Request(found.group(1), found.group(2), spec_dir=f"{SPECS}/{found.group(3)}")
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


def resolve(hub, request):
    """Return the Target a request is for, or raise Unresolved."""
    try:
        return _resolve(hub, request)
    except Unavailable as unavailable:
        raise Unresolved("unavailable", why=unavailable.reason) from None


def _resolve(hub, request):
    about = hub.about()
    slug = about["slug"]
    main_sha = hub.branch_head(MAIN)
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

    names = hub.directory(SPECS, main_sha) or []
    if len(names) > MAX_SPECS:
        raise Unresolved("unavailable", why="too_many_specs")
    declared = {}
    for name in names:
        text = hub.file(f"{SPECS}/{name}/spec.md", main_sha)
        if text is not None:
            declared[name] = issue_reference(text, slug)

    # Which pair is meant.
    if request.issue_number is not None:
        number = request.issue_number
        if number not in issues:
            raise Unresolved("not_an_issue" if hub.issue(number) is not None else "issue_not_found", issue=number)
        candidates = names_by_issue[number] | {name for name, numbers in declared.items() if number in numbers}
        if not candidates:
            raise Unresolved("no_spec_reference", issue=number)
        if len(candidates) > 1:
            raise Unresolved("conflicting_specs", issue=number, specs=sorted(candidates))
        name = next(iter(candidates))
        if name not in declared:
            raise Unresolved("spec_not_found", spec=f"{SPECS}/{name}")
    else:
        name = request.spec_dir[len(SPECS) + 1:]
        if name not in declared:
            raise Unresolved("spec_not_found", spec=request.spec_dir)
        candidates = {n for n, referred in names_by_issue.items() if name in referred} | declared[name]
        if not candidates:
            raise Unresolved("no_related_issue", spec=request.spec_dir)
        if len(candidates) > 1:
            raise Unresolved("conflicting_issues", spec=request.spec_dir, issues=sorted(candidates))
        number = next(iter(candidates))
        if number not in issues:
            raise Unresolved("not_an_issue" if hub.issue(number) is not None else "issue_not_found", issue=number)

    # The other direction must agree: one spec for the issue, one issue for the spec.
    for_spec = {n for n, referred in names_by_issue.items() if name in referred} | declared[name]
    if for_spec - {number}:
        raise Unresolved("conflicting_issues", spec=f"{SPECS}/{name}", issues=sorted(for_spec | {number}))
    for_issue = names_by_issue[number] | {other for other, numbers in declared.items() if number in numbers}
    if for_issue - {name}:
        raise Unresolved("conflicting_specs", issue=number, specs=sorted(for_issue | {name}))

    issue = issues[number]
    native = (issue.get("type") or {}).get("name") if isinstance(issue.get("type"), dict) else None
    if not native:
        raise Unresolved("no_issue_type", issue=number)
    segment = normalize_type(native)
    if segment is None:
        raise Unresolved("invalid_issue_type", issue=number)

    # Pull requests the issue points at: by a link in its text, or by GitHub's own record.
    linked = set().union(*(pull_references(text, slug) for text in said[number]))
    for event in hub.timeline(number):
        source = (event.get("source") or {}).get("issue") or {}
        if event.get("event") == "cross-referenced" and source.get("pull_request") \
                and (source.get("repository") or {}).get("id") == about["id"]:
            linked.add(source["number"])
        if event.get("event") == "connected" and isinstance((event.get("subject") or {}).get("number"), int):
            linked.add(event["subject"]["number"])

    spec_dir = f"{SPECS}/{name}"
    return Target(
        spec=RepositorySpec(repository_id=about["id"], repository_slug=slug, spec_dir=spec_dir, basename=name,
                            main_sha=main_sha, related_issue=number),
        issue=RelatedIssue(repository_id=about["id"], issue_id=issue["id"], issue_number=number,
                           issue_url=issue.get("html_url") or f"https://github.com/{slug}/issues/{number}",
                           native_type=native, normalized_type=segment,
                           spec_references=[spec_dir], linked_pr_ids=sorted(linked)))
