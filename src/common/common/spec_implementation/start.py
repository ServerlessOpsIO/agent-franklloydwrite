"""From a request to the target repository's command being started.

A request comes in a conversation, from a caller whose identity was verified
before it got here. `Workflow.request` answers it at once. It only
reads GitHub and writes the run's record: nothing is written to GitHub while
a person waits. What it can answer:

- the request names no GitHub issue, or more than one: it is asked for one,
  and nothing is fetched. A spec named in the request is not a target;
- the issue cannot be opened: said so, without saying whether it exists or
  whether the app is installed there, which is all that decides where the
  workflow works, and
  with the advice to try again only when GitHub itself says it is unavailable
  for now. It is tried once, before anything else is read, and nothing is
  read after it;
- the spec, its issue or the issue's type cannot be established: said so, with
  the reason, and no invitation to go on regardless. The same when the app is
  denied something it must read, before or after the issue opened: that is not
  an unfinished Plan, and nobody can wave it through;
- a question about the same work waits for somebody else: said so. It stays
  theirs, as it was asked, and only they can answer it;
- something stands in the way that the requester may wave through: an
  unfinished Plan phase, or an implementation of their own that already exists
  and stopped. Each is named with its reason and the exact words that answer
  it. The two are separate questions with separate answers, each for what was
  shown and used once;
- existing work that is not this workflow's, or that changed under it: said
  so. No words make that go on;
- otherwise the run is queued. That is a place in the queue, and not a start.

A queued run is begun by a tick (`begin`), which holds the run
while it works: it checks that GitHub still has the same repository under the
run's name, that an attempt can be made here, isolated, and that
the repository's command is in the pinned checkout, makes the branch, records
the start on the issue and reads it back from there. Then the requester is
told of the start, where they asked, and only then is an attempt started.
A step that fails stops the start there, except for that message: whatever
becomes of it, the issue has the start and the work goes on. That the command
runs is kept on the run and in the log, and is not a message of its own. The
requester is told of a blocker with what had been
confirmed by then, and nothing more.
"""

import hashlib
from dataclasses import dataclass, field
from typing import Any, Dict

from common.spec_implementation import (ACTIVE, AWAITING_CONSENT, BLOCKED, IMPLEMENTING, MODE_IMPLEMENTATION,
                                        PAUSED, QUEUED, TARGET_SKILL, Blocked)
from common.spec_implementation import branch as branches
from common.spec_implementation import evidence as evidences
from common.spec_implementation import github as transport
from common.spec_implementation import jobs, logs, notices, resolve, wording
from common.spec_implementation import journal as journals
from common.spec_implementation.github import Unavailable, required
from common.spec_implementation.notices import UNCERTAIN, UNDELIVERED
from common.spec_implementation.notices import Outcome as Sent
from common.spec_implementation.state import (ATTEMPT_SECONDS, OVERRIDE, RESUME, Conflict, Run, consume, grant,
                                              granted)

# The steps of a start, in order, as the journal names them and as they are reported.
STEPS = (((branches.ACTION, branches.STEP), "branch"), ((journals.COMMENT, journals.START), "start_comment"))


@dataclass
class Outcome:
    """What a request or a confirmation came to: one fixed word, what to say, and the facts behind it."""

    code: str
    text: str
    detail: Dict[str, Any] = field(default_factory=dict)


class NoRoom(Exception):
    """An attempt is already under way here. The run keeps its turn and is looked at again at the next tick."""


class Workflow:
    """The coordinator: everything the workflow decides, wired to where it runs."""

    def __init__(self, store, app, executor, notify, clock):
        self.store = store
        self.app = app
        self.executor = executor      # makes attempts (see `able`), or None where none can be made
        self.notify = notify          # notify(reply context, code, detail) -> what is known of it, or None
        self.clock = clock
        self.journal = journals.Journal(store)
        self.protected = ()           # paths this deployment adds to what is never written
        self._hubs = {}               # owner/name in lower case -> the operations on it

    # --- parts ----------------------------------------------------------------

    def hub(self, slug):
        """Return the operations on one repository. Whether the app may use them is GitHub's answer."""
        name = slug.lower()
        if name not in self._hubs:
            self._hubs[name] = transport.GitHub(self.app, slug)
        return self._hubs[name]

    def recorded(self, run):
        """Return the operations on a recorded run's repository, once GitHub has said that it is still that one.

        A name can pass to another repository. Raises Blocked when it did or
        when the app has no access to it any more, and Unavailable when GitHub
        could not be asked just now.
        """
        hub = self.hub(run.repository)
        with required("repository"):
            about = hub.about()
        if about["id"] != run.repository_id:
            raise Blocked("repository", transport.ANOTHER)
        return hub

    def confirmed(self, run):
        """Return the steps of the run that GitHub is known to have, by name and in order."""
        done, _ = self.journal.progress(run)
        # The start is confirmed when it was read back from the issue, which is when it is a milestone.
        names = [name for key, name in STEPS if key in done and (
            name != "start_comment" or journals.START in run.milestones)]
        if run.commits:
            names.append("commits")
        if run.pr or (branches.PULL, branches.PULL) in done:
            names.append("pull_request")
        if journals.PR_OPENED in run.milestones:
            names.append("pr_opened_comment")
        if any(step.split(":")[0] == journals.READY for step in run.milestones):
            names.append("ready_comment")
        return names

    def send(self, run, code, to=None, **detail):
        """Send the requester one message where they asked, once. Return what is known of it (`notices`)."""
        if self.notify is None:
            return Sent(UNDELIVERED, "no_way")
        try:
            return self.notify(to or run.reply_context, code, dict(
                detail, spec=wording.target(run.repository, run.spec_dir), branch=(run.branch or {}).get("name"),
                again=wording.again(run.repository, run.issue_number)))
        except Exception:
            return Sent(UNCERTAIN, "failed")  # its text may quote the message

    def tell(self, run, code, **detail):
        """Tell the requester something where they asked. Return False only when they certainly were not told.

        A message that may have arrived counts as told: saying it again is worse.
        """
        return self.send(run, code, **detail).state != UNDELIVERED

    # --- a message in a conversation --------------------------------------------

    def handle(self, text, requester):
        """Answer a message that is for the workflow. Return None for any other message."""
        if resolve.is_request(text):
            # How many issues the message names is settled first, from the message alone: before
            # any repository is looked at.
            try:
                request = resolve.parse(text)
            except resolve.Ambiguous:
                return self._logged("request", Outcome("ambiguous_issue", wording.ambiguous_issue()))
            except resolve.Invalid:
                return self._logged("request", Outcome("missing_issue", wording.missing_issue()))
            return self.request(request, requester)
        found = resolve.confirmation(text)
        if found is None:
            return None
        kind, request = found
        if kind == RESUME:
            return self.resume(request, requester)
        return self._logged(kind, self._confirm(kind, request, requester))

    def request(self, request, requester):
        """Answer a request for new work on the one issue it names."""
        return self._logged("request", self._request(request, requester))

    def resume(self, request, requester):
        """Answer a yes to the question whether to go on with work that stopped."""
        return self._logged(RESUME, self._confirm(RESUME, request, requester))

    @staticmethod
    def _logged(kind, answer):
        """Log what a request or an answer came to, and nothing of what was asked or by whom."""
        logs.outcome("asked", kind=kind, code=answer.code)
        return answer

    def _look(self, hub, request):
        """Return (target, Plan evidence, what exists under the branch name, the branch name).

        Raises Unresolved. Everything is read from GitHub now, whatever was read before.
        """
        target = resolve.resolve(hub, request)
        name = branches.name(target.issue.normalized_type, target.spec.basename)
        try:
            evidence = evidences.probe(hub, target, self.clock())
            found = branches.discover(hub, name)
        except Unavailable as unavailable:
            raise resolve.unread(unavailable) from None
        return target, evidence, found, name

    @staticmethod
    def _unresolved(unresolved, request):
        detail = {key: value for key, value in unresolved.detail.items() if key != "why"}
        return Outcome("unresolved", wording.unresolved(unresolved.reason, detail, request.slug),
                       {"reason": unresolved.reason, **detail})

    def _stopped_by_existing(self, run, hub, held, step, found):
        """Answer that what exists stops the request. A run that was waiting on it is stopped too."""
        existing = branches.summary(found)
        existing["branch"] = existing["branch"] or found["branch"]
        confirmed = self.confirmed(run) if run is not None and held != branches.NOT_OWNED else []
        if run is not None and run.state == AWAITING_CONSENT:
            run.state = BLOCKED
            run.blocker = {"step": step, "reason": held, "detail": {"branch": found["branch"]},
                           "source": "workflow", "at": self.clock()}
            try:
                self.store.save(run)
            except Conflict:
                pass
        return Outcome("blocked", wording.blocked(step, held, existing), {
            "step": step, "reason": held, "branch": found["branch"], "pulls": existing["pulls"],
            "confirmed": confirmed})

    @staticmethod
    def _asked_by(run, requester):
        """Put who asks, and where to answer them, on a run's record. Only a request does this: a confirmation
        changes neither.

        Who they are in Slack says nothing about who they are on GitHub. An ID
        that was verified earlier stays with the same person and the same
        generation, and with no other.
        """
        if run.requester_principal != requester.principal:
            run.requester_github_user_id = None
        run.requester_principal = requester.principal
        run.reply_context = dict(requester.reply_context)

    @staticmethod
    def _fill(run, target, evidence, found):
        """Put what was just read on a run's record."""
        run.repository = target.spec.repository_slug
        run.issue_id, run.issue_number = target.issue.issue_id, target.issue.issue_number
        run.issue_type = target.issue.normalized_type
        run.main_sha = target.spec.main_sha
        run.planned_task_ids = list(evidence["planned_task_ids"])
        run.plan_evidence = evidence
        run.warning_revision = evidence["warning_revision"]
        run.duplicate_artifacts = {"branch": found["branch"], "head": found["head"],
                                   "pulls": [pull["number"] for pull in found["pulls"]],
                                   "revision": found["revision"]}

    def _answer(self, run, evidence, found, name, needed, changed=False, resumed=False):
        """Answer for a run whose record is written: waiting for consent, or queued."""
        spec = wording.target(run.repository, run.spec_dir)
        if needed:
            return Outcome("awaiting_consent", wording.awaiting_consent(
                spec, run.spec_dir, run.issue_number, evidences.failures(evidence), branches.summary(found),
                needed, changed), {
                    "spec": spec, "plan": evidences.failures(evidence), "existing": branches.summary(found),
                    "needed": list(needed), "changed": changed})
        verified = evidences.verified(evidence)
        detail = {"spec": spec, "branch": name, "issue": run.issue_number, "plan_verified": verified}
        if resumed:
            detail["resumed"] = True
        return Outcome("queued", wording.queued(spec, name, run.issue_number, verified, resumed,
                                                journals.START in run.milestones), detail)

    @staticmethod
    def _not_opened(request, temporary=False):
        return Outcome("issue_not_opened", wording.issue_not_opened(request.slug, request.issue_number, temporary),
                       {"issue": request.issue_number, "temporary": temporary})

    def _request(self, request, requester):
        hub = self.hub(request.slug)
        # The issue itself, once, before anything else is read. If it does not open, nothing is.
        opening = hub.open_issue(request.issue_number)
        logs.outcome("issue_opening", outcome=opening.outcome, why=opening.why)
        if not opening.opened:
            return self._not_opened(request, opening.outcome == transport.TEMPORARILY_UNAVAILABLE)
        try:
            target, evidence, found, name = self._look(hub, request)
        except resolve.Unresolved as unresolved:
            if unresolved.reason == "issue_not_opened":
                # It opened, and then was not among the repository's issues. Why is not known.
                return self._not_opened(request)
            return self._unresolved(unresolved, request)
        spec = wording.target(target.spec.repository_slug, target.spec.spec_dir)
        run = self.store.load(target.spec.repository_id, target.spec.spec_dir)
        if run is not None and run.state == PAUSED:
            # It waits for one sentence from the person who asked, and asking again is not that sentence.
            return Outcome("paused", wording.paused(spec, (run.pr or {}).get("url")),
                           {"spec": spec, "state": run.state, "pull": (run.pr or {}).get("url")})
        if run is not None and run.state in ACTIVE:
            return Outcome("in_progress", wording.in_progress(spec, run.state), {"spec": spec, "state": run.state})

        held, step = branches.ownership(run, found, self.store.intents(run) if run else [], hub.bot)
        if held in (branches.NOT_OWNED, branches.DIVERGED):
            return self._stopped_by_existing(run, hub, held, step, found)

        needed = ([] if evidences.verified(evidence) else [OVERRIDE]) + ([RESUME] if held == branches.OWNED else [])
        if needed and run is not None and run.state == AWAITING_CONSENT \
                and run.requester_principal != requester.principal:
            # Somebody else was asked about this work. It stays their question: who asked, where, and what was shown.
            return Outcome("awaiting_requester", wording.awaiting_requester(spec), {"spec": spec, "state": run.state})
        old = run
        if held != branches.OWNED:
            # Nothing of an earlier run is left on GitHub: this is a new run of the target.
            run = Run(repository_id=target.spec.repository_id, spec_dir=target.spec.spec_dir)
        self._asked_by(run, requester)
        self._fill(run, target, evidence, found)
        # A new request is a new question. An earlier yes does not answer it.
        run.override_decision = run.resume_decision = None
        run.state, run.due_at = (AWAITING_CONSENT, None) if needed else (QUEUED, self.clock())
        try:
            if run is old:
                self.store.save(run)
            elif old is not None:
                self.store.replace(old, run)
            else:
                self.store.create(run)
        except Conflict:
            # Somebody else's request for the same target was written first.
            now = self.store.load(target.spec.repository_id, target.spec.spec_dir)
            state = now.state if now else QUEUED
            return Outcome("in_progress", wording.in_progress(spec, state), {"spec": spec, "state": state})
        return self._answer(run, evidence, found, name, needed)

    def _confirm(self, kind, request, requester):
        """Answer one of the two confirmations, for the target it names."""
        hub = self.hub(request.slug)
        try:
            about = hub.about()
        except Unavailable as unavailable:
            return self._unresolved(resolve.unread(unavailable), request)
        run = self.store.load(about["id"], request.spec_dir)
        if run is not None and run.state == PAUSED and kind == RESUME:
            return self._resume_following(run, requester)
        if run is None or run.state != AWAITING_CONSENT or kind not in self._asked(run):
            return Outcome("not_outstanding", wording.not_outstanding())
        if requester.principal != run.requester_principal:
            return Outcome("not_requester", wording.not_requester())

        # What was shown when the question was asked, against what is there now.
        shown = {OVERRIDE: run.warning_revision, RESUME: (run.duplicate_artifacts or {}).get("revision")}
        was_resume = RESUME in self._asked(run)
        try:
            target, evidence, found, name = self._look(hub, request)
        except resolve.Unresolved as unresolved:
            return self._unresolved(unresolved, request)
        held, step = branches.ownership(run, found, self.store.intents(run), hub.bot)
        if held in (branches.NOT_OWNED, branches.DIVERGED) or (was_resume and held != branches.OWNED):
            return self._stopped_by_existing(run, hub, held if held != branches.NONE else branches.DIVERGED,
                                             step or branches.STEP, found)
        now = {OVERRIDE: evidence["warning_revision"], RESUME: found["revision"]}
        needed = ([] if evidences.verified(evidence) else [OVERRIDE]) + ([RESUME] if held == branches.OWNED else [])
        changed = kind in needed and shown[kind] != now[kind]

        self._fill(run, target, evidence, found)
        if kind in needed and not changed:
            grant(run, kind, requester.principal, now[kind], self.clock())
        outstanding = [gate for gate in needed if not granted(run, gate, now[gate])]
        if not outstanding:
            for gate in needed:
                consume(run, gate, now[gate], self.clock())
            run.state, run.due_at, run.blocker = QUEUED, self.clock(), None
        try:
            self.store.save(run)
        except Conflict:
            return Outcome("not_outstanding", wording.not_outstanding())
        return self._answer(run, evidence, found, name, outstanding, changed=changed,
                            resumed=not outstanding and RESUME in needed)

    def _resume_following(self, run, requester):
        """Go on following a pull request whose checks were pending too long, when the one who asked says so."""
        from common.spec_implementation import watch
        if requester.principal != run.requester_principal:
            return Outcome("not_requester", wording.not_requester())
        spec, pull = wording.target(run.repository, run.spec_dir), (run.pr or {}).get("url")
        try:
            watch.resume(self, run)
        except Conflict:
            return Outcome("not_outstanding", wording.not_outstanding())
        return Outcome("resumed", wording.resumed(spec, pull), {"spec": spec, "pull": pull})

    @staticmethod
    def _asked(run):
        """Return which confirmations a waiting run asked for and has not been given."""
        evidence, existing = run.plan_evidence, run.duplicate_artifacts or {}
        asked = []
        if evidence and not evidences.verified(evidence) and not granted(run, OVERRIDE, run.warning_revision):
            asked.append(OVERRIDE)
        owns = bool(run.branch) or bool(existing.get("head") or existing.get("pulls"))
        if owns and not granted(run, RESUME, existing.get("revision")):
            asked.append(RESUME)
        return asked

    # --- stopping -------------------------------------------------------------

    def stop(self, run, blocked, source="workflow"):
        """Stop a held run on a blocker, and tell the requester with what was confirmed by then."""
        if run.job:
            run.job["finished"] = True  # its attempt is no longer heard
        run.state, run.due_at = BLOCKED, None
        notices.supersede(run, notices.READY, notices.STARTED)
        run.blocker = {"step": blocked.step, "reason": blocked.reason, "detail": dict(blocked.detail),
                       "source": source, "at": self.clock(), "told": False}
        self.store.save(run)
        logs.outcome("run_blocked", run, step=blocked.step, reason=blocked.reason, source=source,
                     commits=len(run.commits), pull=(run.pr or {}).get("number"))
        confirmed = self.confirmed(run)
        if self.tell(run, "blocked", step=blocked.step, reason=blocked.reason, source=source, confirmed=confirmed,
                     commits=len(run.commits), pull=(run.pr or {}).get("url")):
            run.blocker["told"] = True
            self.store.save(run)

    # --- what an attempt reports ------------------------------------------------

    @staticmethod
    def invoked(run, job):
        """The attempt proved the command was started. That is progress, kept and logged, and told to nobody:
        the start was told when the issue had it."""
        logs.outcome("command_started", run, mode=job["mode"], job_id=job["job_id"], sha=job["checkout_sha"])

    def result(self, run, job, result):
        """Take an attempt's result for a held run. Return the acknowledgement, or None while it is held."""
        from common.spec_implementation import delivery
        return delivery.result(self, run, job, result)


# --- what a tick does with a run -----------------------------------


def _command(hub, sha):
    """Return {"path", "digest"} of the one command at a commit. Raises Blocked when it is not there."""
    with required("skill"):
        for path in jobs.SKILL_PATHS:
            text = hub.file(path, sha)
            if text is not None:
                return {"path": path, "digest": hashlib.sha256(text.encode("utf-8")).hexdigest()}
        hub.about()  # it is missing only from a repository that is still to be seen
    raise Blocked("skill", "missing_command")


def fetched(hub, sha):
    """Return (the one command, the archive of the repository) at a commit. Raises Blocked without either."""
    skill = _command(hub, sha)
    with required("checkout"):
        archive = hub.checkout(sha)
    if len(archive) > jobs.MAX_CHECKOUT_BYTES:
        raise Blocked("checkout", "too_large")
    return skill, archive


def able(workflow):
    """Return when an attempt can be made here and now. Nothing is written before it can.

    Raises Blocked when this deployment cannot keep a repository's commands
    apart from everything else, and NoRoom when it is at work on another
    attempt. There is no other way to do the work, and none is looked for.
    """
    if workflow.executor is None:
        raise Blocked("launch", "attempt_unavailable")
    if not workflow.executor.free():
        raise NoRoom()
    workflow.executor.check()


def _start(workflow, run, hub, name):
    """Have the run's start on its issue, confirmed, and tell the requester of it. Raises Blocked without it.

    Nothing is worked on or published before the issue has the start. The
    message follows from the issue and holds nothing up: it is kept with the
    milestone, once for a generation, and sent now if it is due. A run whose
    start was confirmed before there was such a message is not given one.
    """
    if journals.START not in run.milestones:
        failures = [] if evidences.verified(run.plan_evidence) else evidences.failures(run.plan_evidence)
        try:
            with required("start_comment"):
                workflow.journal.started(run, hub,
                                         wording.start_comment(run.spec_dir, name, failures, run.issue_number))
        except journals.ReportingFailed as failed:
            raise Blocked("start_comment", failed.reason, **failed.detail) from None
        notices.record(run, notices.STARTED, journals.START, None, workflow.clock(), issue=run.issue_number)
        workflow.store.save(run)
    notices.tell(workflow, run, notices.STARTED)


def begin(workflow, run):
    """Start the first attempt at a queued run. The caller holds the run.

    In order, and stopping at the first that fails: the repository is still
    the run's, an attempt can be made here, the command is in the checkout,
    the branch is the run's own, the start is confirmed on the issue, a job is
    issued and an attempt started. Work that is all done and only has to be
    delivered needs no attempt, and needs the start on the issue all the same.
    """
    notices.abandoned(run)
    hub = workflow.recorded(run)
    name = branches.name(run.issue_type, run.spec_dir.rsplit("/", 1)[-1])
    journal, intents = workflow.journal, workflow.store.intents(run)
    resumed = bool(run.branch) or any(intent.get("action") == branches.ACTION for intent in intents)

    if resumed:
        # The run's own branch, as it stands. Nothing is made or posted twice.
        if run.branch is None:
            branches.prepare(journal, hub, run, name)
        from common.spec_implementation import delivery
        if delivery.owed(run):
            _start(workflow, run, hub, name)
        if delivery.resume(workflow, run, hub):
            return  # all of its work is pushed: it needs its pull request, not an attempt
        sha = branches.reconcile(run, hub, workflow.store.intents(run))
    else:
        sha = run.main_sha
    able(workflow)
    skill, archive = fetched(hub, sha)

    branches.prepare(journal, hub, run, name)
    _start(workflow, run, hub, name)

    job = jobs.issue(run, MODE_IMPLEMENTATION, sha, skill, workflow.clock())
    run.job, run.state, run.blocker = job, IMPLEMENTING, None
    now = workflow.clock()
    run.due_at = min(job["expires_at"], now + ATTEMPT_SECONDS, notices.next_at(run, now) or job["expires_at"])
    run.backoff = 0
    workflow.store.save(run)  # the job is the run's before an attempt can ask for it
    if not workflow.executor.start(run, job, archive):
        raise Blocked("launch", "attempt_unavailable")
    logs.outcome("attempt_started", run, mode=job["mode"], job_id=job["job_id"], sha=sha)


__all__ = ["NoRoom", "Outcome", "Workflow", "able", "begin", "TARGET_SKILL"]
