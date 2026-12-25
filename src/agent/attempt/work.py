"""One attempt at a job, from being told what to do to the last report.

This is the untrusted side. It runs with the repository's own code in a
sandbox the agent makes for one attempt (see `sandbox.py` beside this folder),
and imports nothing of the agent. There is no GitHub credential and no AWS
credential here, and no network of its own. What it has is:

- a folder that is thrown away afterwards, with the pinned checkout in it as an
  archive;
- one channel to the coordinator (`Door`): it asks a question, on one line, and
  gets an answer, on one line;
- two sockets the agent listens on, for the model and for ordinary outbound
  connections. They are offered to the programs here as addresses on this
  machine (`forward.py`). The key to the model is not here.

What happens, in order:

1. The job is asked for, and the commit it pins is unpacked.
2. The command the job names is looked for in that checkout, at the two places
   it may be defined. It must be `/speckit-implement` exactly. If it is not
   there, that is reported and nothing is run in its place.
3. The SDK is asked whether it has loaded that command from the checkout. Only
   then is the command started, and once the model has answered it the
   coordinator is told it was started.
4. After each tool the skill uses, the spec's tasks.md is read. Tasks newly
   marked done are a publication unit: the files changed since the last unit
   are handed over with those task IDs, and the skill is held until the
   coordinator acknowledges the unit as published. Without an acknowledgement
   the skill does not go on.
5. When the skill ends, what is left is reported: done and validated, with any
   last changes, or a blocker.

Whatever is said here is a claim. The coordinator checks all of it.
"""

import asyncio
import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import checkpoint, forward

VERSION = 1
COMMAND = "/speckit-implement"
ARCHIVE = "checkout.tar.gz"
NO_KEY = "the-key-is-not-here"  # the SDK's program wants one; the agent puts the real one in its place
IMPLEMENTATION, CI_CORRECTION, REVIEW_CORRECTION = "implementation", "ci_correction", "review_correction"

ASK_SECONDS = 60           # how long a question that could not be taken is asked again
ASK_AGAIN_SECONDS = 10     # between two askings of the same thing
ACK_SECONDS = 20 * 60      # how long a publication unit waits to be acknowledged
HOOK_SECONDS = ACK_SECONDS + 5 * 60
LAST_SECONDS = 5 * 60      # kept back at the end of the job's time, for the last report
MAX_TURNS = 500

# Answers after which there is nothing more to say: the run was stopped, or waits on this job no longer.
OVER = ("blocked", "discarded", "finished", "expired", "no_job", "wrong_job", "wrong_run_id", "wrong_generation",
        "stale_lease")
AGAIN = ("busy", "unavailable")  # the question was not taken; it may be asked again

# What the skill may use. There is nobody to ask, so anything else is refused.
TOOLS = ["Skill", "Read", "Write", "Edit", "MultiEdit", "Glob", "Grep", "Bash", "TodoWrite"]


class Stop(Exception):
    """The job ends here. With a step and a reason there is a blocker to report; without, there is not."""

    def __init__(self, step=None, reason=None):
        super().__init__(f"{step}: {reason}")
        self.step, self.reason = step, reason


# --- the coordinator --------------------------------------------------------------


class Door:
    """The one channel to the coordinator: a question on a line, an answer on a line."""

    def __init__(self, questions, answers, sleep=time.sleep, clock=time.time):
        self.questions, self.answers = questions, answers  # where questions are written, and answers read
        self.sleep, self.clock = sleep, clock
        self.one_at_a_time = threading.Lock()

    def _once(self, what, body):
        with self.one_at_a_time:
            try:
                self.questions.write(json.dumps({"ask": what, "body": body}) + "\n")
                self.questions.flush()
                line = self.answers.readline()
            except (OSError, ValueError):
                line = ""
        try:
            answer = json.loads(line)
        except ValueError:
            answer = None
        if not isinstance(answer, dict):
            raise Stop()  # The agent has let go of this attempt.
        return answer

    def ask(self, what, body=None, until=None):
        """Return the answer. A question that could not be taken yet is asked again until `until`."""
        until = self.clock() + ASK_SECONDS if until is None else until
        while True:
            answer = self._once(what, body)
            if answer.get("error") not in AGAIN or self.clock() + ASK_AGAIN_SECONDS >= until:
                return answer
            self.sleep(ASK_AGAIN_SECONDS)

    def job(self):
        answer = self.ask("job")
        if not isinstance(answer.get("job"), dict):
            raise Stop()  # Not this attempt's job any more. There is nobody to tell.
        return answer["job"]

    def invoked(self, invocation):
        return self.ask("invoked", {"invocation": invocation}).get("recorded") is True

    def result(self, body, wait=0):
        """Report a result. Return the answer; with `wait`, ask again that long for an acknowledgement."""
        until = self.clock() + max(wait, ASK_SECONDS)
        while True:
            answer = self.ask("result", body, until)
            if answer.get("error") or answer.get("ack") or not wait \
                    or self.clock() + ASK_AGAIN_SECONDS >= until:
                return answer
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
    """Return a reason as one short word of the kind the coordinator takes."""
    kept = "".join(letter if letter.isalnum() or letter in "_.-" else "_" for letter in str(text or "").lower())
    kept = kept.strip("_.-")[:64]
    return kept if kept and kept[0].isalnum() else default


class Work:
    """A job's checkout and what has been handed over from it so far."""

    def __init__(self, door, job, root, clock=time.time):
        self.door, self.job, self.root, self.clock = door, job, Path(root), clock
        self.parent = job["expected_parent"]
        self.base = checkpoint.snapshot(self.root)
        self.planned, done = checkpoint.tasks(self.root, job["spec_dir"])
        self.reported = list(done or [])   # tasks that were done before this job, or are published
        self.invocation = None
        self.invoked = False
        self.stop = None                   # the Stop that ended the session, if one did

    # --- the command ---

    def find_command(self):
        found = checkpoint.skill(self.root)
        if found is None or self.job.get("command") != COMMAND:
            raise Stop("invoke", "skill_missing")
        self.invocation = {"command": COMMAND, "skill_path": found[0], "skill_digest": found[1], "invoked": True}

    def started(self):
        if not self.door.invoked(self.invocation):
            raise Stop()  # The coordinator does not take this job's word any more.
        self.invoked = True

    # --- publication units ---

    def _body(self, status, **more):
        job = self.job
        body = {"version": VERSION, "job_id": job["job_id"], "run_id": job["run_id"],
                "generation": job["generation"], "lease_epoch": job["lease_epoch"], "status": status,
                "task_ids": [], "reference": (job.get("scope") or {}).get("reference"),
                "expected_parent": self.parent, "validation": None, "blocker": None, "changes": None,
                "invocation": self.invocation if self.invoked else None}
        body.update(more)
        return body

    def _hand_over(self, status, task_ids, changes, now):
        """Report one unit and wait until it is acknowledged as published. Raises Stop when it is not."""
        answer = self.door.result(
            self._body(status, task_ids=list(task_ids), validation={"passed": True},
                       changes=checkpoint.pack(changes) if changes else None), wait=ACK_SECONDS)
        ack, error = answer.get("ack"), answer.get("error")
        if error in OVER:
            raise Stop()  # The coordinator stopped the run, or the job is no longer this attempt's.
        if error and error not in AGAIN:
            raise Stop("checkpoint", _code(error, "rejected"))
        if not ack:
            raise Stop("publish", "no_acknowledgement")
        published = checkpoint.acknowledged(ack, self.job["job_id"], self.parent, status)
        if published is None:
            raise Stop("publish", "wrong_acknowledgement")  # not this unit's: nothing is built on it
        self.parent = published
        self.base = now
        self.reported.extend(task_ids)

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
        self.door.result(self._body("blocked", blocker={"step": stop.step, "reason": stop.reason}))


def environment(model_url, proxy_url, spec_dir):
    """Return what the SDK's program is given: the ways out, and where the spec is."""
    here = "127.0.0.1,localhost"
    return {
        "ANTHROPIC_BASE_URL": model_url,
        "ANTHROPIC_API_KEY": NO_KEY,
        "HTTP_PROXY": proxy_url, "HTTPS_PROXY": proxy_url, "NO_PROXY": here,
        "http_proxy": proxy_url, "https_proxy": proxy_url, "no_proxy": here,
        # The program calls the model and nothing else: no update check, no usage reports.
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        # Spec Kit's scripts find the spec by these when the branch is not named after it.
        "SPECIFY_FEATURE": spec_dir.rsplit("/", 1)[-1],
        "SPECIFY_FEATURE_DIRECTORY": spec_dir,
    }


async def run(door, model, workspace, ways, session=sdk_session, clock=time.time):
    """Do the job in `workspace`, where the checkout's archive is. Return the process's exit status.

    `ways` is (the model's address here, the outbound proxy's address here).
    """
    try:
        job = door.job()
    except Stop:
        return 1
    work = None
    try:
        archive = Path(workspace) / ARCHIVE
        try:
            root = checkpoint.extract(archive.read_bytes(), Path(workspace) / "checkout")
        except (OSError, checkpoint.Unusable) as unusable:
            raise Stop("checkout", getattr(unusable, "reason", "checkout_unavailable")) from None
        checkpoint.prepare(root, job["branch"])
        work = Work(door, job, root, clock)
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
                session(job, root, environment(*ways, job["spec_dir"]), model, started, after_tool), timeout=seconds)
        except asyncio.TimeoutError:
            raise Stop("session", "time_limit") from None
        except Stop:
            raise
        except Exception as error:  # The SDK or its program could not be run. Its text is not kept.
            raise Stop("session", _code(type(error).__name__, "failed")) from None
        work.finish(outcome)
        return 0
    except Stop as stop:
        (work or _bare(door, job)).blocked(stop)
        return 0 if stop.step is None else 2


def _bare(door, job):
    """Return a Work that can report a blocker met before there was a checkout."""
    work = Work.__new__(Work)
    work.door, work.job, work.parent = door, job, job.get("expected_parent")
    work.invocation, work.invoked = None, False
    return work


def _channel():
    """Take the two ends of the channel for this process alone, and leave nothing readable in their place."""
    answers, questions = os.dup(0), os.dup(1)  # not passed on to the programs started here
    nothing = os.open(os.devnull, os.O_RDWR)
    for number in (0, 1, 2):
        os.dup2(nothing, number)
    return os.fdopen(questions, "w", encoding="utf-8"), os.fdopen(answers, "r", encoding="utf-8")


def main(model, workspace, model_socket, proxy_socket):
    door = Door(*_channel())
    ways = (f"http://127.0.0.1:{forward.listen(model_socket)}", f"http://127.0.0.1:{forward.listen(proxy_socket)}")
    return asyncio.run(run(door, model, workspace, ways))

