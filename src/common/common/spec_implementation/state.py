"""What the workflow remembers between one request, tick or attempt's question and the next.

A run is the workflow's record of one implementation target: one spec
directory of one repository. There is at most one for a target, so a second
request for the same spec finds the first one's record and cannot start beside
it. A record is written only by a caller that read its current version, so two
workers cannot both change it; the one that loses is told (Conflict) and does
nothing.

What is kept is IDs, SHAs, states and times. No credential, no source, no text
of an issue, a comment or a conversation is stored here.

Three things guard a run against being worked on twice:

- the version: every write names the version it read;
- the lease: one worker at a time holds a run, for a few minutes, and a worker
  whose lease has run out finds that out before each write it makes to GitHub;
- the job's own numbers: an attempt's result is taken only for the job, the
  generation and the lease it was issued under.

The work on a job goes on for much longer than a worker holds the run. So an
attempt has a lease of its own, in a record beside the run's: it is renewed
for as long as the attempt lives, and once it has lapsed the attempt is taken
for dead. Renewing it does not touch the run's record.

A run that waits for its requester's answer has a pointer to it, kept under
the person, so that what waits for somebody can be found. It proves nothing:
the run is read each time, and it decides.

The table behind it is small: get, put with a condition, delete, query by key
prefix, and the runs that are due. DynamoTable is the real one.
"""

import dataclasses
import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from common.spec_implementation import AWAITING_CONSENT, PAUSED, SCHEDULED, notices

RUN = "run"
INTENT = "intent#"
ATTEMPT = "attempt#"
LEASE_SECONDS = 300
ATTEMPT_SECONDS = 300
MAX_DUE = 25
BACKOFF_FIRST = 60
BACKOFF_MOST = 60 * 60
DISPATCHER = ("dispatcher", "cursor")

RESUME = "resume"

WAITING = "waiting#"
# What a run in each of these states waits for its requester to answer.
KINDS = {AWAITING_CONSENT: "stopped_work", PAUSED: "pending_checks"}


class Conflict(Exception):
    """The record was changed, made or leased by someone else first. Nothing was written."""


class Stale(Exception):
    """An attempt's result is not for the job this run is waiting on. The reason is one fixed word."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def key(repository_id, spec_dir):
    return f"run#{int(repository_id)}#{spec_dir}"


@dataclass
class Run:
    """One implementation target and how far the workflow has come with it."""

    # --- which target, and which attempt at it ---
    repository_id: int
    spec_dir: str
    repository: str = ""                 # owner/name, as GitHub spells it
    run_id: str = ""
    generation: int = 1                  # goes up when a finished target is started again
    state: str = AWAITING_CONSENT
    version: int = 0

    # --- who asked, and where to answer them ---
    requester_principal: str = ""
    requester_github_user_id: Optional[int] = None  # verified by earlier versions only; no request sets it
    reply_context: Dict[str, Any] = field(default_factory=dict)  # where they asked, wherever they confirm

    # --- what was resolved ---
    issue_id: Optional[int] = None
    issue_number: Optional[int] = None
    issue_type: Optional[str] = None     # normalized, as the branch's first part
    main_sha: Optional[str] = None       # the commit of main everything was read at
    planned_task_ids: List[str] = field(default_factory=list)

    # --- what was found of the Plan, and of earlier work, and the yes to going on with it ---
    plan_evidence: Optional[Dict[str, Any]] = None
    duplicate_artifacts: Optional[Dict[str, Any]] = None  # the branch and pull requests found, and their revision
    resume_decision: Optional[Dict[str, Any]] = None

    # --- what the workflow made ---
    branch: Optional[Dict[str, Any]] = None     # name, starting_sha, recorded_head, owner_run_id
    commits: List[Dict[str, Any]] = field(default_factory=list)
    pr: Optional[Dict[str, Any]] = None
    last_observed_head: Optional[str] = None
    milestones: Dict[str, Any] = field(default_factory=dict)

    # --- work in hand ---
    job: Optional[Dict[str, Any]] = None        # the job the run is waiting on
    invocations: List[Dict[str, Any]] = field(default_factory=list)  # evidence that the skill was started
    publishing: Optional[Dict[str, Any]] = None  # a commit made and not yet confirmed on the branch
    completion: Optional[Dict[str, Any]] = None  # the accepted, validated end of the planned work
    watch: Dict[str, Any] = field(default_factory=dict)       # what following the checks has seen
    directives: Dict[str, Any] = field(default_factory=dict)  # review comments, by ID, without their text
    blocker: Optional[Dict[str, Any]] = None
    unreported: List[Dict[str, Any]] = field(default_factory=list)  # milestones not yet confirmed on the issue
    notices: List[Dict[str, Any]] = field(default_factory=list)     # what they are told once, and what became of it

    # --- when it is next looked at, and by whom ---
    due_at: Optional[float] = None
    backoff: int = 0
    lease_epoch: int = 0
    lease_until: Optional[float] = None
    created_at: Optional[float] = None
    updated_at: Optional[float] = None

    @property
    def target_key(self):
        return (self.repository_id, self.spec_dir)

    @property
    def pk(self):
        return key(self.repository_id, self.spec_dir)

    def to_item(self):
        item = dataclasses.asdict(self)
        item.update(pk=self.pk, sk=RUN)
        return item

    @classmethod
    def from_item(cls, item):
        names = {known.name for known in dataclasses.fields(cls)}
        return cls(**{name: value for name, value in item.items() if name in names})


def new_run_id():
    return uuid.uuid4().hex[:20]


# --- consent ------------------------------------------------------------------
#
# A yes is for the one thing the requester was shown: the existing branch and
# pull requests with a given revision. It is used once. It is no use for
# another target, or after what was shown has changed.


def grant(run, principal, revision, now):
    """Record that the requester said yes to going on with what `revision` names."""
    run.resume_decision = {"revision": revision, "principal": principal, "granted_at": now, "consumed_at": None}


def granted(run, revision):
    """Say whether there is an unused yes for exactly this revision."""
    decision = run.resume_decision
    return bool(decision and revision is not None and decision.get("revision") == revision
                and decision.get("consumed_at") is None
                and decision.get("principal") == run.requester_principal)


def consume(run, revision, now):
    """Use the yes up. Return whether there was one to use."""
    if not granted(run, revision):
        return False
    run.resume_decision["consumed_at"] = now
    return True


# --- the store ----------------------------------------------------------------


class Store:
    """Runs and their mutation intents, in a table."""

    def __init__(self, table, clock):
        self.table = table
        self.clock = clock

    # --- runs ---

    def load(self, repository_id, spec_dir):
        item = self.table.get(key(repository_id, spec_dir), RUN)
        return Run.from_item(item) if item else None

    def again(self, run):
        """Return the run as it now is in the table."""
        return self.load(run.repository_id, run.spec_dir)

    def _put(self, run, expect):
        now = self.clock()
        run.created_at = run.created_at or now
        run.updated_at = now
        if run.state not in SCHEDULED:
            # Only work that goes on by itself is in the index of due runs, and a notice that is still owed.
            run.due_at = notices.outstanding(run)
        if run.state in KINDS:
            # First, so that there is no run that waits and cannot be found. One too many does no harm.
            self.table.put({"pk": WAITING + run.requester_principal, "sk": run.pk, "repository": run.repository,
                            "issue_number": run.issue_number, "spec_dir": run.spec_dir, "kind": KINDS[run.state],
                            "reply_context": run.reply_context})
        self.table.put(run.to_item(), expect=expect)

    def create(self, run):
        """Claim a target that has no record. Raises Conflict when it has one."""
        run.run_id = run.run_id or new_run_id()
        run.version = 1
        self._put(run, "absent")
        return run

    def replace(self, old, run):
        """Start a target again in place of a finished record, as the next generation."""
        run.run_id = new_run_id()
        run.generation = old.generation + 1
        run.version = old.version + 1
        self._put(run, old.version)
        return run

    def save(self, run):
        """Write a run that was read at its current version. Raises Conflict when it has moved on."""
        read = run.version
        run.version = read + 1
        try:
            self._put(run, read)
        except Conflict:
            run.version = read
            raise
        return run

    def waiting(self, principal):
        """Return (pointer, run) for each run that waits for this person. A pointer to any other is removed."""
        found = []
        for item in self.table.query(WAITING + principal, f"{RUN}#"):
            held = self.table.get(item["sk"], RUN)
            run = Run.from_item(held) if held else None
            if run and run.requester_principal == principal and KINDS.get(run.state) == item["kind"]:
                found.append((item, run))
            else:
                self.table.delete(item["pk"], item["sk"])
        return found

    def answered(self, run):
        """Forget that a run waited for its requester: it does not any more."""
        self.table.delete(WAITING + run.requester_principal, run.pk)

    def due(self, limit, cursor=None):
        """Return (runs whose time has come, where to go on from or None), at most MAX_DUE of them."""
        items, after = self.table.due(self.clock(), min(max(limit, 1), MAX_DUE), cursor)
        return [Run.from_item(item) for item in items if item], after

    def defer(self, run, retry_after=None):
        """Put a held run off: twice as long as last time, and no sooner than was asked for.

        Whatever a step changed in memory before it stopped is dropped: the
        run is as it is stored. One another worker has by now is left alone.
        """
        held = self.again(run)
        if held is None or held.run_id != run.run_id or held.lease_epoch != run.lease_epoch:
            return
        held.backoff = min(max(held.backoff * 2, BACKOFF_FIRST), BACKOFF_MOST)
        held.due_at = self.clock() + max(held.backoff, retry_after or 0)
        try:
            self.save(held)
        except Conflict:
            return
        vars(run).update(vars(held))

    # --- leases ---

    def claim(self, run, seconds=LEASE_SECONDS):
        """Take the run for this worker. Raises Conflict when another holds it or changed it."""
        if run.lease_until is not None and run.lease_until > self.clock():
            raise Conflict()
        held = (run.lease_epoch, run.lease_until)
        run.lease_epoch += 1
        run.lease_until = self.clock() + seconds
        try:
            self.save(run)
        except Conflict:
            run.lease_epoch, run.lease_until = held
            raise
        return run.lease_epoch

    def release(self, run):
        """Give the run up. A worker that no longer holds it changes nothing."""
        if not self.holds(run):
            return False
        run.lease_until = None
        try:
            self.save(run)
        except Conflict:
            return False
        return True

    def holds(self, run):
        """Say whether this worker's lease is still the run's, read from the table now."""
        now = self.again(run)
        return bool(now and now.run_id == run.run_id and now.generation == run.generation
                    and now.lease_epoch == run.lease_epoch
                    and now.lease_until is not None and now.lease_until > self.clock())

    # --- an attempt's own lease ---

    @staticmethod
    def _attempt_sk(run_id, job_id):
        return f"{ATTEMPT}{run_id}#{job_id}"

    def keep_alive(self, run, job_id, seconds=ATTEMPT_SECONDS):
        """Say that the attempt at a job is alive. Return until when it is taken to be."""
        until = self.clock() + seconds
        self.table.put({"pk": run.pk, "sk": self._attempt_sk(run.run_id, job_id), "leased_until": until})
        return until

    def alive_until(self, run, job_id):
        """Return until when an attempt is taken to be alive, or None when nothing says it is."""
        held = self.table.get(run.pk, self._attempt_sk(run.run_id, job_id))
        return held.get("leased_until") if held else None

    def alive(self, run, job_id):
        until = self.alive_until(run, job_id)
        return until is not None and until > self.clock()

    def end_attempt(self, run, job_id):
        """Forget the lease of an attempt that is over, however it ended."""
        self.table.delete(run.pk, self._attempt_sk(run.run_id, job_id))

    # --- an attempt's results ---

    def accept(self, run, result):
        """Check that a result is for the job this run is waiting on. Raises Stale when it is not."""
        job = run.job
        if not job or job.get("finished"):
            raise Stale("no_job")
        for name in ("run_id", "generation"):
            if result.get(name) != getattr(run, name):
                raise Stale(f"wrong_{name}")
        if result.get("job_id") != job.get("job_id"):
            raise Stale("wrong_job")
        if result.get("lease_epoch") != job.get("lease_epoch"):
            raise Stale("stale_lease")
        if job.get("expires_at") is not None and job["expires_at"] <= self.clock():
            raise Stale("expired")
        return job

    # --- mutation intents ---

    @staticmethod
    def _intent_sk(run_id, action, step):
        return f"{INTENT}{run_id}#{action}#{step}"

    def intent(self, run, action, step):
        return self.table.get(run.pk, self._intent_sk(run.run_id, action, step))

    def put_intent(self, run, intent, new=False):
        """Write an intent. A new one must not be there yet: Conflict says another worker began it."""
        item = dict(intent, pk=run.pk, sk=self._intent_sk(run.run_id, intent["action"], intent["logical_step"]))
        read = item.get("version", 0)
        item["version"] = read + 1
        self.table.put(item, expect="absent" if new else read)
        intent["version"] = item["version"]
        return intent

    def drop_intent(self, run, action, step):
        self.table.delete(run.pk, self._intent_sk(run.run_id, action, step))

    def intents(self, run):
        return self.table.query(run.pk, f"{INTENT}{run.run_id}#")

    # --- where the dispatcher had got to ---

    def cursor(self):
        held = self.table.get(*DISPATCHER)
        return held.get("cursor") if held else None

    def set_cursor(self, cursor):
        if cursor is None:
            self.table.delete(*DISPATCHER)
        else:
            self.table.put({"pk": DISPATCHER[0], "sk": DISPATCHER[1], "cursor": cursor})


class DynamoTable:
    """The table in DynamoDB. A record is kept whole as JSON, beside the attributes it is found by.

    Keys: pk and sk. `version` is what a conditional write names. A record
    with a due time also has `due` (one fixed value) and `due_at`, which is all
    the index of due runs holds, so a record with no due time is not in it.
    """

    INDEX = "due"

    def __init__(self, name, client=None):
        self.name = name
        self._client = client

    def client(self):
        if self._client is None:
            import boto3
            self._client = boto3.client("dynamodb")
        return self._client

    @staticmethod
    def _key(pk, sk):
        return {"pk": {"S": pk}, "sk": {"S": sk}}

    def get(self, pk, sk):
        found = self.client().get_item(TableName=self.name, Key=self._key(pk, sk), ConsistentRead=True)
        item = found.get("Item")
        return json.loads(item["doc"]["S"]) if item else None

    def put(self, item, expect=None):
        stored = {**self._key(item["pk"], item["sk"]),
                  "doc": {"S": json.dumps(item, sort_keys=True)},
                  "version": {"N": str(int(item.get("version", 0)))}}
        if item.get("due_at") is not None:
            stored["due"] = {"S": self.INDEX}
            stored["due_at"] = {"N": str(int(item["due_at"]))}
        more = {}
        if expect == "absent":
            more = {"ConditionExpression": "attribute_not_exists(pk)"}
        elif expect is not None:
            more = {"ConditionExpression": "#v = :v", "ExpressionAttributeNames": {"#v": "version"},
                    "ExpressionAttributeValues": {":v": {"N": str(int(expect))}}}
        refused = False
        try:
            self.client().put_item(TableName=self.name, Item=stored, **more)
        except Exception as error:
            code = getattr(error, "response", {}).get("Error", {}).get("Code")
            if code != "ConditionalCheckFailedException":
                raise
            refused = True
        if refused:
            raise Conflict()

    def delete(self, pk, sk):
        self.client().delete_item(TableName=self.name, Key=self._key(pk, sk))

    def query(self, pk, prefix):
        found, start = [], None
        while True:
            more = {"ExclusiveStartKey": start} if start else {}
            page = self.client().query(
                TableName=self.name, ConsistentRead=True,
                KeyConditionExpression="pk = :pk AND begins_with(sk, :sk)",
                ExpressionAttributeValues={":pk": {"S": pk}, ":sk": {"S": prefix}}, **more)
            found.extend(json.loads(item["doc"]["S"]) for item in page.get("Items", []))
            start = page.get("LastEvaluatedKey")
            if not start:
                return found

    def due(self, before, limit, cursor=None):
        """Return (records due by `before`, where to go on from).

        The index is read a moment behind the table, so what it gives is where
        to look, and each record is then read from the table itself.
        """
        more = {"ExclusiveStartKey": cursor} if cursor else {}
        page = self.client().query(
            TableName=self.name, IndexName=self.INDEX, Limit=limit,
            KeyConditionExpression="#d = :d AND due_at <= :t",
            ExpressionAttributeNames={"#d": "due"},
            ExpressionAttributeValues={":d": {"S": self.INDEX}, ":t": {"N": str(int(before))}}, **more)
        found = [self.get(item["pk"]["S"], item["sk"]["S"]) for item in page.get("Items", [])]
        return [item for item in found if item], page.get("LastEvaluatedKey")
