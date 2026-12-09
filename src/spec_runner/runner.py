"""One job of the spec runner, from the broker's first answer to the last report.

The container is started with three things: the broker's address
(BROKER_URL), the job's token (JOB_TOKEN) and the model's name (MODEL_ID).
There is no GitHub credential and no AWS credential here, and the network
reaches the broker and nothing else. The model is called through the broker
too: the Claude Agent SDK is pointed at the broker's /model path, with the
job's token where an API key would go.

What happens, in order:

1. The job is fetched, and the commit it pins is unpacked into a folder that
   is thrown away with the container.
2. The command the job names is looked for in that checkout, at the two places
   it may be defined. It must be `/specify-implement` exactly. If it is not
   there, that is reported and nothing is run in its place.
3. The SDK is asked whether it has loaded that command from the checkout. Only
   then is the command started, and once the model has answered it the broker
   is told it was started (/invoked).
4. After each tool the skill uses, the spec's tasks.md is read. Tasks newly
   marked done are a publication unit: the files changed since the last unit
   are handed to the broker with those task IDs, and the skill is held until
   the coordinator acknowledges the unit as published. Without an
   acknowledgement the skill does not go on.
5. When the skill ends, what is left is reported: done and validated, with any
   last changes, or a blocker.

Nothing here logs a token, a file's contents or anything the model said. A log
line is an outcome and IDs.
"""

import asyncio
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import checkpoint

VERSION = 1
COMMAND = "/specify-implement"
IMPLEMENTATION, CI_CORRECTION, REVIEW_CORRECTION = "implementation", "ci_correction", "review_correction"

CALL_SECONDS = 60          # one request to the broker; its API gives up after 29
ASK_AGAIN_SECONDS = 10     # between two askings of the same thing
ACK_SECONDS = 20 * 60      # how long a publication unit waits to be acknowledged
HOOK_SECONDS = ACK_SECONDS + 5 * 60
LAST_SECONDS = 5 * 60      # kept back at the end of the job's time, for the last report
MAX_TURNS = 500
MAX_DOWNLOAD_BYTES = 200 * 1024 * 1024

# What the skill may use. There is nobody to ask, so anything else is refused.
TOOLS = ["Skill", "Read", "Write", "Edit", "MultiEdit", "Glob", "Grep", "Bash", "TodoWrite"]


class Stop(Exception):
    """The job ends here. With a step and a reason there is a blocker to report; without, there is not."""

    def __init__(self, step=None, reason=None):
        super().__init__(f"{step}: {reason}")
        self.step, self.reason = step, reason


def log(what, **more):
    print(json.dumps({"runner": what, **more}, sort_keys=True), flush=True)


# --- the broker -------------------------------------------------------------------


def _send(method, url, headers, body, timeout):
    """Make one HTTP request. Return (status, body)."""
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(MAX_DOWNLOAD_BYTES + 1)
    except urllib.error.HTTPError as error:
        return error.code, error.read(1024 * 1024)


class Broker:
    """The four requests a runner may make, and the two addresses the broker hands out."""

    def __init__(self, url, token, send=_send, sleep=time.sleep, clock=time.time):
        self.url, self.token = url.rstrip("/"), token
        self.send, self.sleep, self.clock = send, sleep, clock

    def _ask(self, method, path, body=None, until=None):
        """Return (status, answer). A request the broker could not take yet is made again until `until`."""
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        until = self.clock() + CALL_SECONDS if until is None else until
        while True:
            status, answer = None, None
            try:
                status, raw = self.send(method, self.url + path, headers, data, CALL_SECONDS)
                answer = json.loads(raw) if raw else {}
            except Exception:  # A dropped connection, a timeout, or an answer that is not the broker's.
                status = None
            again = status is None or status == 423 or status >= 500 or not isinstance(answer, dict)
            if not again:
                return status, answer
            if self.clock() + ASK_AGAIN_SECONDS >= until:
                return status or 0, answer if isinstance(answer, dict) else {}
            self.sleep(ASK_AGAIN_SECONDS)

    def job(self):
        status, answer = self._ask("GET", "/job")
        if status != 200:
            raise Stop()  # Not this runner's job any more, or never was. There is nobody to tell.
        return answer

    def checkout(self, job):
        status, data = None, None
        try:
            status, data = self.send("GET", job["checkout_url"], {}, None, 300)
        except Exception:
            pass
        if status != 200 or data is None or len(data) > MAX_DOWNLOAD_BYTES:
            raise Stop("checkout", "checkout_unavailable")
        return data

    def invoked(self, job, invocation):
        status, _ = self._ask("POST", "/invoked", {"job_id": job["job_id"], "invocation": invocation})
        return status == 200

    def store(self, name, data):
        """Put one file of proposed changes where the coordinator will read it. Return what names it."""
        status, where = self._ask("POST", "/artifact", {"name": name})
        if status != 200:
            raise Stop("checkpoint", "artifact_refused")
        sent = None
        try:
            sent, _ = self.send("PUT", where["url"], {"Content-Type": "application/json"}, data, 300)
        except Exception:
            pass
        if sent not in (200, 201, 204):
            raise Stop("checkpoint", "artifact_not_stored")
        return {"key": where["key"], "digest": hashlib.sha256(data).hexdigest()}

    def result(self, body, wait=0):
        """Report a result. Return (status, answer); with `wait`, ask again that long for an acknowledgement."""
        until = self.clock() + max(wait, CALL_SECONDS)
        while True:
            status, answer = self._ask("POST", "/result", body, until)
            if status != 200 or answer.get("ack") or self.clock() + ASK_AGAIN_SECONDS >= until or not wait:
                return status, answer
            self.sleep(ASK_AGAIN_SECONDS)  # Taken, and not yet published: the unit is still held.


# --- the skill's session ----------------------------------------------------------


@dataclass
class Outcome:
    """How a session with the skill ended."""

    loaded: bool                  # the SDK had the command to run
    error: Optional[str] = None   # why it ended badly, as one word, or None


def arguments(job):
    """Return what the command is told besides its name: the spec, the branch and the work's bounds."""
    scope = job.get("scope") or {}
    lines = [f"Spec directory: {job['spec_dir']}", f"Branch: {job['branch']}"]
    if job["mode"] == IMPLEMENTATION:
        lines.append("Implement the unfinished tasks of this spec, in order. Mark each task [X] in its tasks.md "
                     "as soon as it is done and before starting the next. Do not push, and do not open a pull "
                     "request: what you change is published for you, one task group at a time.")
    elif job["mode"] == CI_CORRECTION:
        lines.append("Correct only what makes the required check below fail on this branch. Change nothing "
                     "else. Do not push.")
        lines.append(f"Check: {scope.get('check', '')}")
    else:
        lines.append("Carry out only the review request below, on this branch. Change nothing else. Do not push.")
        lines.append(f"Review comment: {scope.get('reference', '')}")
        where = scope.get("location") or {}
        if where.get("path"):
            lines.append(f"Made on: {where['path']}" + (f", line {where['line']}" if where.get("line") else ""))
        lines.append(f"Request: {scope.get('directive', '')}")
    return "\n".join(lines)


async def sdk_session(job, root, environment, model, started, after_tool):
    """Run the command in the checkout with the Claude Agent SDK. Return an Outcome.

    started() is awaited once the model has answered the command. after_tool()
    is awaited after each tool the skill uses and returns True to end the session.
    """
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, HookMatcher, ResultMessage

    async def hook(hook_input, tool_use_id, context):
        if await after_tool():
            return {"continue_": False, "stopReason": "The work is being held."}
        return {}

    options = ClaudeAgentOptions(
        model=model,
        cwd=str(root),
        # The checkout's own .claude folder, and no other: that is where the command is.
        setting_sources=["project"],
        allowed_tools=list(TOOLS),
        permission_mode="dontAsk",
        hooks={"PostToolUse": [HookMatcher(hooks=[hook], timeout=HOOK_SECONDS)]},
        max_turns=MAX_TURNS,
        env=environment,
        stderr=lambda line: None,  # It may quote the repository or the model.
    )
    told, result, error = False, None, None
    async with ClaudeSDKClient(options=options) as client:
        # Asked before anything is sent: without the command, the model is never called.
        offered = (await client.get_server_info() or {}).get("commands") or []
        names = [entry.get("name") if isinstance(entry, dict) else entry for entry in offered]
        if COMMAND.lstrip("/") not in names:
            return Outcome(loaded=False)
        await client.query(f"{COMMAND} {arguments(job)}")
        async for message in client.receive_response():
            if isinstance(message, AssistantMessage) and message.error:
                error = str(message.error)
            elif isinstance(message, AssistantMessage) and not told:
                told = True
                await started()
            elif isinstance(message, ResultMessage):
                result = message
    if result is None:
        return Outcome(loaded=True, error=error or "no_result")
    if result.is_error or error:
        return Outcome(loaded=True, error=error or result.subtype or "failed")
    return Outcome(loaded=True)


# --- one job ----------------------------------------------------------------------


def _code(text, default):
    """Return a reason as one short word of the kind the broker takes."""
    kept = "".join(letter if letter.isalnum() or letter in "_.-" else "_" for letter in str(text or "").lower())
    kept = kept.strip("_.-")[:64]
    return kept if kept and kept[0].isalnum() else default


class Work:
    """A job's checkout and what has been handed over from it so far."""

    def __init__(self, broker, job, root, clock=time.time):
        self.broker, self.job, self.root, self.clock = broker, job, Path(root), clock
        self.parent = job["expected_parent"]
        self.base = checkpoint.snapshot(self.root)
        self.planned, done = checkpoint.tasks(self.root, job["spec_dir"])
        self.reported = list(done or [])   # tasks that were done before this job, or are published
        self.invocation = None
        self.invoked = False
        self.units = 0
        self.stop = None                   # the Stop that ended the session, if one did

    # --- the command ---

    def find_command(self):
        found = checkpoint.skill(self.root)
        if found is None or self.job.get("command") != COMMAND:
            raise Stop("invoke", "skill_missing")
        self.invocation = {"command": COMMAND, "skill_path": found[0], "skill_digest": found[1], "invoked": True}

    def started(self):
        if not self.broker.invoked(self.job, self.invocation):
            raise Stop()  # The coordinator does not take this job's word any more.
        self.invoked = True
        log("invoked", job_id=self.job["job_id"], mode=self.job["mode"])

    # --- publication units ---

    def _body(self, status, **more):
        job = self.job
        body = {"version": VERSION, "job_id": job["job_id"], "run_id": job["run_id"],
                "generation": job["generation"], "lease_epoch": job["lease_epoch"], "status": status,
                "task_ids": [], "reference": (job.get("scope") or {}).get("reference"),
                "expected_parent": self.parent, "validation": None, "blocker": None, "artifact": None,
                "invocation": self.invocation if self.invoked else None}
        body.update(more)
        return body

    def _hand_over(self, status, task_ids, changes, now):
        """Report one unit and wait until it is acknowledged as published. Raises Stop when it is not."""
        artifact = None
        if changes:
            self.units += 1
            artifact = self.broker.store(f"unit-{self.units}.json", checkpoint.pack(changes))
        code, answer = self.broker.result(
            self._body(status, task_ids=list(task_ids), validation={"passed": True}, artifact=artifact),
            wait=ACK_SECONDS)
        ack = answer.get("ack") if code == 200 else None
        if not ack:
            if code == 200:
                raise Stop("publish", "no_acknowledgement")
            if code == 400:
                raise Stop("checkpoint", _code(answer.get("error"), "rejected"))
            raise Stop()  # The coordinator stopped the run, or the job is no longer this runner's.
        published = checkpoint.acknowledged(ack, self.job["job_id"], self.parent, status)
        if published is None:
            raise Stop("publish", "wrong_acknowledgement")  # not this unit's: nothing is built on it
        self.parent = published
        self.base = now
        self.reported.extend(task_ids)
        log(status, job_id=self.job["job_id"], tasks=list(task_ids), files=len(changes))

    def _newly_done(self):
        _, done = checkpoint.tasks(self.root, self.job["spec_dir"])
        return [task for task in done or [] if task not in self.reported]

    def after_tool(self):
        """Hand over the tasks newly marked done, if any. Return True when the session must end."""
        if self.stop is not None:
            return True
        try:
            if self.clock() > self.job["expires_at"] - LAST_SECONDS:
                raise Stop("session", "time_limit")
            if self.job["mode"] != IMPLEMENTATION or not self.invoked:
                return False
            newly = self._newly_done()
            if newly:
                changes, now = self._changes()
                self._hand_over("checkpoint", newly, changes, now)
        except Stop as stop:
            self.stop = stop
            return True
        return False

    def _changes(self):
        try:
            return checkpoint.changed(self.base, self.root, self.job["max_artifact_bytes"])
        except checkpoint.Unusable as unusable:
            raise Stop("checkpoint", unusable.reason) from None

    # --- the end ---

    def finish(self, outcome):
        """Report how the job ended: the last unit and completion, or raise Stop with the blocker."""
        if self.stop is not None:
            raise self.stop
        if not outcome.loaded:
            raise Stop("invoke", "command_not_loaded")
        if not self.invoked:
            raise Stop("invoke", _code(outcome.error, "not_started"))
        if outcome.error:
            raise Stop("session", _code(outcome.error, "failed"))
        task_ids = []
        if self.job["mode"] == IMPLEMENTATION:
            all_tasks, done = checkpoint.tasks(self.root, self.job["spec_dir"])
            if all_tasks is None:
                raise Stop("prerequisites", "tasks_missing")
            wanted = self.job.get("planned_task_ids") or all_tasks
            if not wanted or [task for task in wanted if task not in done]:
                raise Stop("validate", "tasks_unfinished")
            task_ids = self._newly_done()
        changes, now = self._changes()
        if self.job["mode"] != IMPLEMENTATION and not changes:
            raise Stop("validate", "nothing_changed")
        self._hand_over("validated_complete", task_ids, changes, now)

    def blocked(self, stop):
        """Report a blocker. Whether the report arrives changes nothing here."""
        if stop.step is None:
            return
        self.broker.result(self._body("blocked", blocker={"step": stop.step, "reason": stop.reason}))
        log("blocked", job_id=self.job["job_id"], step=stop.step, reason=stop.reason)


def environment(broker_url, token, spec_dir):
    """Return what the SDK's program is given: the way to the model, and where the spec is."""
    return {
        "ANTHROPIC_BASE_URL": f"{broker_url.rstrip('/')}/model",
        "ANTHROPIC_API_KEY": token,
        # The program calls the model and nothing else: no update check, no usage reports.
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        # Spec Kit's scripts find the spec by these when the branch is not named after it.
        "SPECIFY_FEATURE": spec_dir.rsplit("/", 1)[-1],
        "SPECIFY_FEATURE_DIRECTORY": spec_dir,
    }


async def run(broker, model, workspace, session=sdk_session, clock=time.time):
    """Do the broker's job in `workspace`. Return the process's exit status."""
    try:
        job = broker.job()
    except Stop:
        log("no_job")
        return 1
    work = None
    try:
        try:
            root = checkpoint.extract(broker.checkout(job), Path(workspace) / "checkout")
        except checkpoint.Unusable as unusable:
            raise Stop("checkout", unusable.reason) from None
        checkpoint.prepare(root, job["branch"])
        work = Work(broker, job, root, clock)
        work.find_command()

        async def started():
            try:
                await asyncio.to_thread(work.started)
            except Stop as stop:
                work.stop = stop

        async def after_tool():
            return await asyncio.to_thread(work.after_tool)

        seconds = max(job["expires_at"] - clock() - LAST_SECONDS / 2, 1)
        try:
            outcome = await asyncio.wait_for(
                session(job, root, environment(broker.url, broker.token, job["spec_dir"]), model,
                        started, after_tool), timeout=seconds)
        except asyncio.TimeoutError:
            raise Stop("session", "time_limit") from None
        except Stop:
            raise
        except Exception as error:  # The SDK or its program could not be run. Its text is not kept.
            raise Stop("session", _code(type(error).__name__, "failed")) from None
        work.finish(outcome)
        log("complete", job_id=job["job_id"])
        return 0
    except Stop as stop:
        (work or _bare(broker, job)).blocked(stop)
        return 0 if stop.step is None else 2


def _bare(broker, job):
    """Return a Work that can report a blocker met before there was a checkout."""
    work = Work.__new__(Work)
    work.broker, work.job, work.parent = broker, job, job.get("expected_parent")
    work.invocation, work.invoked = None, False
    return work


def main():
    url, token, model = (os.environ.get(name) for name in ("BROKER_URL", "JOB_TOKEN", "MODEL_ID"))
    if not (url and token and model):
        log("not_configured")
        return 1
    # The token is passed on only where it is needed: to the SDK's program, as its key.
    os.environ.pop("JOB_TOKEN", None)
    workspace = tempfile.mkdtemp(prefix="job-")
    try:
        return asyncio.run(run(Broker(url, token), model, workspace))
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
