"""Making an attempt at a job, inside this runtime and apart from it.

This is the trusted side of an attempt. It is given a job by the workflow,
makes a place for it (`sandbox`), opens the two ways out (`mediation`), starts
the untrusted side (`attempt.work`) there and answers what that asks through
the exchange made for that one job. Nothing else passes between the two: no
credential goes in, and what comes out is one line at a time, of a bounded
length, checked by the exchange before anything is done with it.

An attempt takes far longer than the tick that started it. So it goes on in
threads of its own, and AgentCore is told that this session is at work until
it is over. While it lives, its lease is renewed. It is ended, with every
process it started, when

- it is finished;
- the run no longer waits on its job: it was stopped, taken over, or its time
  is up;
- its lease could not be renewed for as long as the lease lasts. Another
  worker may then take it for dead, and it must be.

Its folder is removed however it ended. If this whole machine goes, the lease
lapses, and what becomes of the run is decided by whoever looks at it next.

There is one attempt at a time in a session, and no other way to make one:
where the sandbox does not hold, `check` says so and the work is stopped.
"""

import json
import subprocess
import threading
import time

import mediation
import sandbox
from attempt.work import ARCHIVE
from common.spec_implementation import exchange, logs
from common.spec_implementation.state import ATTEMPT_SECONDS

BEAT_SECONDS = 30
NOT_RENEWED_SECONDS = ATTEMPT_SECONDS - 60  # without a renewal: time enough to be gone before the lease lapses
LAST_WORDS_SECONDS = 15               # between the last question and the process's end
QUESTION_BYTES = 16 * 1024 * 1024     # the largest is a result with its changes, which has a limit of its own
QUESTIONS = 10_000
TASK = "sdd-implement attempt"        # what AgentCore's log calls it


class _Attempt:
    """One attempt under way."""

    def __init__(self, run, job):
        self.target, self.run_id, self.job_id = run.target_key, run.run_id, job["job_id"]
        self.run = run
        self.folder, self.ways, self.process = None, [], None
        self.started, self.running = threading.Event(), False


class Executor:
    """Makes attempts in this session, one at a time.

    model is the deployment's model and key() returns its key. app is the
    AgentCore app, which is told of the work in the background. The workflow
    is given afterwards, because it is itself given this.
    """

    def __init__(self, model, key, app, beat=BEAT_SECONDS):
        self.model, self.key, self.app, self.beat = model, key, app, beat
        self.workflow = None
        self._lock, self._current = threading.Lock(), None

    # --- what the workflow asks of it ---

    def free(self):
        return self._current is None

    def check(self):
        """Return when a repository's commands can be kept apart here. Raises Blocked otherwise."""
        sandbox.check()

    def start(self, run, job, archive):
        """Start an attempt at a job on the archive of its checkout. Return whether it was started."""
        attempt = _Attempt(run, job)
        with self._lock:
            if self._current is not None:
                return False
            self._current = attempt
        thread = threading.Thread(target=self._whole, args=(attempt, archive), daemon=True, name="attempt")
        thread.start()
        attempt.started.wait()
        return attempt.running

    def wait(self, seconds=None):
        """Wait for the attempt under way, if there is one. Return whether there is none any more."""
        until = None if seconds is None else time.monotonic() + seconds
        while self._current is not None and (until is None or time.monotonic() < until):
            time.sleep(0.02)
        return self._current is None

    # --- one attempt, from start to finish ---

    def _whole(self, attempt, archive):
        """The attempt's own thread. The sandbox ends with the thread that started it, so this one stays."""
        task = self.app.add_async_task(TASK)
        try:
            self._launch(attempt, archive)
            attempt.running = True
            attempt.started.set()
            self._watch(attempt)
        except Exception as error:  # pylint: disable=broad-except
            self._note("attempt_failed", attempt, error)
        finally:
            gone = self._clean_up(attempt)
            if gone:  # otherwise nothing else is started beside what is left of it
                self._current = None
            attempt.started.set()
            self.app.complete_async_task(task)

    def _launch(self, attempt, archive):
        self.workflow.store.keep_alive(attempt.run, attempt.job_id)
        attempt.folder = folder = sandbox.Folder()
        (folder / "work" / ARCHIVE).write_bytes(archive)
        attempt.ways.append(mediation.Model(folder / "ways" / "model", self.model, self.key))
        attempt.ways.append(mediation.Outbound(folder / "ways" / "out"))
        attempt.process = sandbox.start(folder, sandbox.python(
            "work", self.model, sandbox.WORK, sandbox.MODEL_SOCKET, sandbox.PROXY_SOCKET))
        threading.Thread(target=self._converse, args=(attempt,), daemon=True, name="attempt-questions").start()

    def _watch(self, attempt):
        """Renew the attempt's lease until its process ends, or until it may no longer go on."""
        clock = self.workflow.clock
        renewed = clock()
        while True:
            try:
                attempt.process.wait(self.beat)
                return
            except subprocess.TimeoutExpired:
                pass
            try:
                if not self._waited_for(attempt):
                    return
                self.workflow.store.keep_alive(attempt.run, attempt.job_id)
                renewed = clock()
            except Exception as error:  # pylint: disable=broad-except
                self._note("attempt_not_renewed", attempt, error)
                # Ended before the lease lapses, and not after: from then on another may be at work.
                if clock() - renewed > NOT_RENEWED_SECONDS:
                    return

    def _waited_for(self, attempt):
        try:
            self._exchange(attempt).held()
        except exchange.Refused:
            return False
        return True

    def _clean_up(self, attempt):
        """End everything the attempt has here. Return whether its process is gone."""
        gone = True
        if attempt.process is not None:
            attempt.process.kill()  # and with it everything in the sandbox
            try:
                attempt.process.wait(LAST_WORDS_SECONDS)
            except subprocess.TimeoutExpired:
                gone = False
                self._note("attempt_not_ended", attempt)
        for way in attempt.ways:
            way.close()
        if attempt.folder is not None and not attempt.folder.remove():
            self._note("attempt_left_files", attempt)
        if gone:
            try:
                self.workflow.store.end_attempt(attempt.run, attempt.job_id)
            except Exception as error:  # pylint: disable=broad-except
                self._note("attempt_not_forgotten", attempt, error)  # its lease lapses by itself
        return gone

    # --- what it asks ---

    def _exchange(self, attempt):
        return exchange.Exchange(self.workflow, *attempt.target, attempt.job_id)

    def _converse(self, attempt):
        """Answer the attempt's questions until it has none, or says something that is not one."""
        process, asked = attempt.process, self._exchange(attempt)
        try:
            for _ in range(QUESTIONS):
                line = process.stdout.readline(QUESTION_BYTES + 1)
                if not line.endswith(b"\n"):
                    break  # it is over, or it does not come to an end
                process.stdin.write(json.dumps(self._answer(attempt, asked, line)).encode("utf-8") + b"\n")
                process.stdin.flush()
        except (OSError, ValueError):
            pass  # It has let go of its end.
        try:
            process.wait(LAST_WORDS_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()

    def _answer(self, attempt, asked, line):
        try:
            question = json.loads(line)
        except (ValueError, RecursionError):
            question = None
        if not isinstance(question, dict) or not isinstance(question.get("ask"), str):
            return {"error": "bad_request"}
        try:
            return asked.ask(question["ask"], question.get("body"))
        except Exception as error:  # pylint: disable=broad-except
            # Its text can quote what was asked. The same question may be asked again.
            self._note("question_failed", attempt, error)
            return {"error": exchange.UNAVAILABLE}

    @staticmethod
    def _note(event, attempt, error=None):
        logs.outcome(event, job_id=attempt.job_id, error=type(error).__name__ if error else None)
