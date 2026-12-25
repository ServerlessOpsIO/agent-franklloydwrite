"""Which pull-request comments the workflow acts on, and for how long each stays good.

Everything written on a pull request is data. One kind of comment is also a
request: a comment on the run's own open pull request that addresses the
workflow's app by name and asks it for something, written by a person GitHub
confirms as

- the person who asked for the implementation, when GitHub's ID for them was
  verified and is on the run. Asking in Slack does not put it there, and
  saying so in a comment does not either,
- someone who may push to the repository (write, maintain or admin), or
- someone who is asked to review this pull request now.

Who that is, is decided by the account's ID, which does not change, and never
by a name. A bot is nobody's voice here, and neither is the app itself.

What is not a request: a remark, an FYI, thanks; a mention in passing; what is
quoted or shown as code; a comment anywhere else. Those change nothing and are
not kept at all.

A request is good only as it stands and only while its author may make it:

- `scan` reads the pull request's comments on every scheduled look and keeps,
  for each request, the data model's `ReviewDirective`: `pr_id`,
  `comment_id`, `revision`, `author_id`, `eligibility_proof`,
  `eligibility_observed_at`, `scope_decision`, `application_state` and
  `correction_commit`. The comment's text is not kept; the revision is a
  digest of it and of when it was last changed.
- `verify` reads the one comment again, and its author's right, from GitHub.
  It is asked before an attempt is started for the request, when the attempt
  fetches what to do, and immediately before the correction is published,
  whether or not the comment changed in between. If the comment is gone, was
  edited, was taken back by its author, or the right cannot be confirmed, the
  answer is `Discarded` and nothing is published.

A request that was carried out is never carried out again. An edited comment
is a new request, decided afresh, with no credit from the one before it.
Nothing here is consent to try another way: a refusal is final for that
revision of the comment.
"""

import hashlib
import re

from common.spec_implementation.github import MAY_WRITE, Unavailable, whole

# What is kept of a request's progress (`ReviewDirective.application_state`).
PENDING = "pending"            # a request from someone who may make it, waiting its turn
EXECUTING = "executing"        # an attempt is at work on it
APPLIED = "applied"            # published, as `correction_commit`
DISCARDED = "discarded"        # no longer what was asked, or no longer theirs to ask: see `reason`
UNAUTHORIZED = "unauthorized"  # its author may not ask
UNVERIFIABLE = "unverifiable"  # GitHub would not say whether its author may ask; looked at again
FAILED = "failed"              # the correction could not be made or was refused: see `reason`
OPEN = (PENDING, EXECUTING, UNVERIFIABLE)

IN_SCOPE = "in_scope"          # on the run's own open pull request, addressed to the app

# Why a request is discarded.
EDITED = "edited"
WITHDRAWN = "withdrawn"
SUPERSEDED = "superseded"
CLOSED = "closed"

MAX_DIRECTIVES = 200
MAX_REQUEST_CHARS = 4000

# A read that failed for one of these reasons will fail the same way next time.
TRANSIENT = "unavailable"

FENCE = re.compile(r"^\s{0,3}(```|~~~)")
REMARK = re.compile(
    r"^(fyi|for your information|for info|heads[- ]up|no action|nothing to do|thanks|thank you|thx|lgtm)\b",
    re.IGNORECASE)
TAKEN_BACK = re.compile(
    r"^(?:please\s+)?(?P<verb>never\s?mind|ignore|disregard|cancel|scratch|forget|withdraw)\b(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL)
ITS_OBJECT = re.compile(
    r"^(that|this|it|the (above|previous|last|earlier)|my( (previous|last|earlier|above))?)"
    r"( (request|comment|ask|message|one))?\s*([.!,;].*)?$", re.IGNORECASE | re.DOTALL)


class Discarded(Exception):
    """A request is no longer good, and nothing may be published for it. The reason is one fixed word."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class Unverifiable(Exception):
    """GitHub would not say whether a person may ask. That is not a yes."""


# --- reading a comment ----------------------------------------------------------


def request(body, bot):
    """Return what a comment asks of the app, as text, or None when it asks nothing.

    A request begins on a line that starts with the app's name as a mention,
    outside a quotation and outside code. It is that line's remainder and the
    lines after it that are not quotations.
    """
    handle = (bot or "").removesuffix("[bot]")
    if not handle or not isinstance(body, str):
        return None
    addressed = re.compile(rf"^@{re.escape(handle)}(?:\[bot\])?(?![\w-])[\s,:]*(.*)$", re.IGNORECASE)
    asked, fenced = None, False
    for line in body.replace("\r\n", "\n").split("\n"):
        if FENCE.match(line):
            fenced = not fenced
            if asked is not None:
                asked.append(line.rstrip())
            continue
        if line.lstrip().startswith(">"):
            continue  # someone else's words
        if asked is not None:
            asked.append(line.rstrip())
            continue
        if fenced or line.startswith(("    ", "\t")):
            continue  # shown as code
        found = addressed.match(line.strip())
        if found:
            asked = [found.group(1).strip()]
    text = "\n".join(asked or []).strip()
    if not text or REMARK.match(text):
        return None
    return text[:MAX_REQUEST_CHARS]


def takes_back(asked):
    """Say whether what a comment asks is only to drop what its author asked before."""
    found = TAKEN_BACK.match((asked or "").strip())
    if not found:
        return False
    verb = "".join(found.group("verb").lower().split())
    rest = found.group("rest").strip()
    if verb == "nevermind" or not rest.strip(" .!,;"):
        return True
    return bool(ITS_OBJECT.match(rest))


def revision(comment):
    """Return a digest of a comment as it stands: its text and when it was last changed."""
    text = f"{comment.get('updated_at')}\n{comment.get('body') or ''}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def _user(comment):
    user = comment.get("user")
    return user if isinstance(user, dict) else {}


def _a_bot(user):
    return user.get("type") == "Bot" or str(user.get("login") or "").endswith("[bot]")


def _order(comment):
    """When a comment was made, to tell earlier from later."""
    return [str(comment.get("created_at") or ""), comment.get("id") or 0]


def _key(comment):
    return str(comment["id"])


# --- who may ask ------------------------------------------------------------------


def eligibility(run, hub, user, pull):
    """Return how GitHub confirms that a person may ask, or None when they may not.

    Raises Unverifiable when GitHub will not say, and Unavailable when it
    could not be asked just now.
    """
    user_id, login = user.get("id"), user.get("login")
    if isinstance(user_id, bool) or not isinstance(user_id, int) or not isinstance(login, str) or _a_bot(user):
        return None
    known = run.requester_github_user_id
    if whole(known) and user_id == known:  # nothing known is nobody, and matches nobody
        return "requester"
    if any(isinstance(asked, dict) and asked.get("id") == user_id
           for asked in pull.get("requested_reviewers") or []):
        return "reviewer"
    try:
        held = hub.permission(login)
    except Unavailable as unavailable:
        if unavailable.reason == TRANSIENT:
            raise
        raise Unverifiable() from None
    # The right must be that account's: a name can pass from one account to another.
    if held.get("permission") in MAY_WRITE and held.get("user_id") == user_id:
        return f"permission:{held['permission']}"
    return None


# --- the pull request's comments, on a scheduled look --------------------------------


def _listing(hub, number):
    """Return every comment on a pull request, in its conversation and on its lines, oldest first."""
    found = [(comment, False) for comment in hub.comments(number)]
    found += [(comment, True) for comment in hub.review_comments(number)]
    return sorted((pair for pair in found if isinstance(pair[0], dict) and "id" in pair[0]),
                  key=lambda pair: _order(pair[0]))


def _taken_back(comment, listed, bot):
    """Say whether a request's own author took it back in a later comment."""
    author, made = _user(comment).get("id"), _order(comment)
    for other, _ in listed:
        if _user(other).get("id") != author or _a_bot(_user(other)) or _order(other) <= made:
            continue
        asked = request(other.get("body"), bot)
        if asked is not None and takes_back(asked):
            return True
    return False


def _job_of(run, record):
    """Return the unfinished job that is at work on a request, or None."""
    job = run.job
    if job and not job.get("finished") and record.get("job_id") == job.get("job_id") \
            and (job.get("scope") or {}).get("reference") == {"comment": record["comment_id"]}:
        return job
    return None


def discard(run, record, reason, state=DISCARDED):
    """Drop a request, and with it the work an attempt has in hand for it. The caller saves the run."""
    job = _job_of(run, record)
    if job is not None:
        job["finished"] = True  # its attempt is no longer heard
    record.update(application_state=state, reason=reason)


def _evaluate(run, hub, comment, is_review, pull, now, superseded):
    user = _user(comment)
    record = {"pr_id": run.pr["id"], "comment_id": comment["id"], "review": bool(is_review),
              "revision": revision(comment), "author_id": user.get("id"), "eligibility_proof": None,
              "eligibility_observed_at": now, "scope_decision": IN_SCOPE, "application_state": PENDING,
              "correction_commit": None, "reason": None, "job_id": None, "made": _order(comment)}
    if superseded:
        record.update(application_state=DISCARDED, reason=SUPERSEDED)
        return record
    try:
        record["eligibility_proof"] = eligibility(run, hub, user, pull)
    except Unverifiable:
        record["application_state"] = UNVERIFIABLE
        return record
    if record["eligibility_proof"] is None:
        record["application_state"] = UNAUTHORIZED
    return record


def scan(run, hub, pull, now):
    """Bring what is kept of the pull request's requests up to what its comments say now.

    Return whether anything kept changed. The caller holds the run and saves
    it. When the comments cannot be read, nothing is acted on and nothing
    else is stopped; when GitHub could not be asked just now, Unavailable.
    """
    try:
        listed = _listing(hub, pull["number"])
    except Unavailable as unavailable:
        if unavailable.reason == TRANSIENT:
            raise
        return False
    bot, before = hub.bot, repr(sorted(run.directives.items()))
    there = {_key(comment) for comment, _ in listed}
    requests = {}
    for comment, is_review in listed:
        if _a_bot(_user(comment)):
            continue
        asked = request(comment.get("body"), bot)
        if asked is not None and not takes_back(asked):
            requests[_key(comment)] = (comment, is_review)

    for key, record in run.directives.items():
        if key not in requests and record["application_state"] in OPEN:
            discard(run, record, EDITED if key in there else WITHDRAWN)

    for key, (comment, is_review) in requests.items():
        record = run.directives.get(key)
        superseded = _taken_back(comment, listed, bot)
        if record is not None and record["revision"] == revision(comment):
            if record["application_state"] in OPEN and superseded:
                discard(run, record, SUPERSEDED)
            elif record["application_state"] == UNVERIFIABLE:
                run.directives[key] = _evaluate(run, hub, comment, is_review, pull, now, False)
            continue
        if record is None and len(run.directives) >= MAX_DIRECTIVES:
            continue  # more than is ever kept: left alone, not acted on
        if record is not None and record["application_state"] in OPEN:
            discard(run, record, EDITED)
        # A comment nobody has seen in this form: a new request, decided afresh.
        run.directives[key] = _evaluate(run, hub, comment, is_review, pull, now, superseded)
    return repr(sorted(run.directives.items())) != before


def waiting(run):
    """Return the requests that wait their turn, oldest first."""
    found = [record for record in run.directives.values() if record["application_state"] == PENDING]
    return sorted(found, key=lambda record: record.get("made") or [])


def of_job(run, job):
    """Return what is kept of the request a job is for, or None."""
    reference = (job.get("scope") or {}).get("reference") or {}
    return run.directives.get(str(reference.get("comment")))


# --- one request, read again --------------------------------------------------------


def _sure(read, *arguments, **named):
    try:
        return read(*arguments, **named)
    except Unavailable as unavailable:
        if unavailable.reason == TRANSIENT:
            raise
        raise Discarded(UNVERIFIABLE) from None


def _on(comment, number):
    """Say whether a comment, as GitHub gives it alone, is on the pull request with this number."""
    for name in ("pull_request_url", "issue_url"):
        where = comment.get(name)
        if isinstance(where, str):
            return where.rstrip("/").rsplit("/", 1)[-1] == str(number)
    return False


def verify(run, hub, record, now):
    """Read a request and its author's right again. Return (what is asked, how the right is confirmed).

    Changes nothing. Raises Discarded when the request is not good any more,
    for whatever reason, and Unavailable when GitHub could not be asked just
    now: in neither case may anything be published for it.
    """
    comment = _sure(hub.comment, record["comment_id"], review=bool(record.get("review")))
    if not isinstance(comment, dict):
        raise Discarded(WITHDRAWN)
    if revision(comment) != record["revision"]:
        raise Discarded(EDITED)
    user = _user(comment)
    if _a_bot(user) or user.get("id") != record["author_id"]:
        raise Discarded(UNAUTHORIZED)
    asked = request(comment.get("body"), hub.bot)
    if asked is None or takes_back(asked):
        raise Discarded(EDITED)

    pull = _sure(hub.pull, run.pr["number"])
    if not isinstance(pull, dict) or pull.get("state") != "open" or pull.get("id") != record["pr_id"] \
            or not _on(comment, pull.get("number")):
        raise Discarded(CLOSED)
    if _taken_back(comment, _sure(_listing, hub, pull["number"]), hub.bot):
        raise Discarded(SUPERSEDED)
    try:
        proof = eligibility(run, hub, user, pull)
    except Unverifiable:
        raise Discarded(UNVERIFIABLE) from None
    if proof is None:
        raise Discarded(UNAUTHORIZED)
    return asked, proof


def location(hub, record):
    """Return where in the change a request was made, for one made on a line, or None."""
    if not record.get("review"):
        return None
    comment = _sure(hub.comment, record["comment_id"], review=True) or {}
    path, line = comment.get("path"), comment.get("line") or comment.get("original_line")
    if not isinstance(path, str) or not path:
        return None
    return {"path": path, "line": line if isinstance(line, int) and not isinstance(line, bool) else None}
