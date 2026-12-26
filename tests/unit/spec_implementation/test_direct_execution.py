"""An attempt from the trusted side: started apart, answered for its one job, and gone when it is over.

The untrusted side is the real one, in a process of its own. Two things are
played: the sandbox, which needs Linux (it has tests of its own), and the
skill's session with the model, which is a few lines of a script.
"""

import http.client
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import direct_execution
import mediation
import sandbox
from common.spec_implementation import BLOCKED, IMPLEMENTING, WATCHING, Blocked, logs
from common.spec_implementation.start import NoRoom, able
from conftest import ISSUE_REQUEST, SLUG, head_of, marked, the_run, TASKS_MD
from fake_anthropic import FakeAnthropic
from real_sandbox import real

AGENT = Path(direct_execution.__file__).parent
KEY = "sk-the-real-key"

# The real untrusted side, with a script where the skill's session with the model would be.
UNTRUSTED = f"""
import asyncio, os, sys, time
from pathlib import Path
sys.path.insert(0, {str(AGENT)!r})
from attempt import work
Path(os.environ["HOLDS"]).write_text(repr(dict(os.environ)))
async def session(job, root, environment, model, started, after_tool):
    await started()
    tasks = root / job["spec_dir"] / "tasks.md"
    for task in job["planned_task_ids"]:
        (root / f"{{task}}.txt").write_text("done by the skill")
        tasks.write_text(tasks.read_text().replace(f"- [ ] {{task}}", f"- [X] {{task}}"))
        if await after_tool():
            break
    return work.Outcome(loaded=True)
sys.exit(asyncio.run(work.run(work.Door(*work._channel()), "m", os.getcwd(), ("http://a", "http://b"), session)))
"""


class App:
    """AgentCore's app, as far as work in the background goes."""

    def __init__(self):
        self.busy = {}

    def add_async_task(self, name, metadata=None):
        self.busy[len(self.busy) + 1] = name
        return len(self.busy)

    def complete_async_task(self, task):
        return self.busy.pop(task, None) is not None


@pytest.fixture
def direct(workflow, monkeypatch, tmp_path):
    """The workflow with the real executor, and `direct.plays`, the script the untrusted side runs."""
    monkeypatch.setattr(sandbox, "check", lambda below=None: None)
    monkeypatch.setattr(direct_execution, "LAST_WORDS_SECONDS", 1)
    executor = direct_execution.Executor("claude-test-model", lambda: KEY, App(), beat=0.05)
    executor.workflow = workflow
    executor.plays, executor.asked, executor.folders = UNTRUSTED, [], []

    def start(folder, inside):
        executor.asked.append(inside)
        executor.folders.append(folder.path)
        assert sorted(path.name for path in (folder / "ways").iterdir()) == ["model", "out"]
        return subprocess.Popen([sys.executable, "-c", executor.plays], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, cwd=folder / "work",
                                env={"HOLDS": str(tmp_path / "holds"), "PATH": "/usr/bin:/bin"})
    monkeypatch.setattr(sandbox, "start", start)
    workflow.executor = executor
    yield executor
    assert executor.wait(3), "an attempt is still under way"


def over(executor, workflow):
    """Everything an attempt had here is gone."""
    assert executor.wait(8) and executor.free()
    assert executor.app.busy == {} and not any(path.exists() for path in executor.folders)
    run = the_run(workflow)
    assert run.job is None or workflow.store.alive_until(run, run.job["job_id"]) is None


@pytest.fixture
def queued(workflow, direct, requester):
    assert workflow.handle(ISSUE_REQUEST, requester).code == "queued"
    return direct


def test_an_attempt_does_the_work_and_the_agent_publishes_it(workflow, queued, tick, github, notices, tmp_path):
    assert tick()["advanced"] == 1
    over(queued, workflow)
    run = the_run(workflow)
    assert run.state == WATCHING and len(github.open_pulls()) == 1
    # One commit for each task group, in order, each built on the one before.
    assert [commit["task_ids"] for commit in run.commits] == [["T001"], ["T002"], ["T003"]]
    files = github.commits[head_of(github)]["files"]
    assert files["T003.txt"] == "done by the skill" and files[TASKS_MD] == marked("T001", "T002", "T003")
    assert notices.codes()[0] == "started"
    [asked] = queued.asked
    assert asked[-4:] == ["claude-test-model", sandbox.WORK, sandbox.MODEL_SOCKET, sandbox.PROXY_SOCKET]
    assert KEY not in str(asked) and KEY not in (tmp_path / "holds").read_text()


def test_the_session_is_at_work_and_takes_no_second_attempt(workflow, queued, tick):
    queued.plays = "import sys; sys.stdin.readline()"
    tick()
    run = the_run(workflow)
    assert not queued.free() and list(queued.app.busy.values()) == [direct_execution.TASK]
    assert workflow.store.alive(run, run.job["job_id"])
    with pytest.raises(NoRoom):
        able(workflow)
    assert queued.start(run, run.job, b"") is False  # and the one under way goes on
    assert not queued.free()
    run.job["finished"] = True
    workflow.store.save(run)
    over(queued, workflow)


def ends(workflow, queued, tick, change):
    """Start an attempt that would never stop by itself, change the run, and see it end."""
    queued.plays = ("import os, signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                    "os.close(1); time.sleep(600)") if change is None else \
        "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(600)"
    tick()
    assert the_run(workflow).state == IMPLEMENTING
    if change is not None:
        assert not queued.wait(0.3)
        change(the_run(workflow))
    over(queued, workflow)


def test_it_ends_when_the_run_is_stopped(workflow, queued, tick):
    def stop(run):
        workflow.store.claim(run)
        workflow.stop(run, Blocked("branch", "diverged"))
    ends(workflow, queued, tick, stop)
    assert the_run(workflow).state == BLOCKED


def test_it_ends_when_another_job_has_taken_its_place(workflow, queued, tick):
    def take_over(run):
        run.job = dict(run.job, job_id="another")
        workflow.store.save(run)
    ends(workflow, queued, tick, take_over)


def test_it_ends_when_its_time_is_up(workflow, queued, tick, clock):
    ends(workflow, queued, tick, lambda run: clock.advance(run.job["expires_at"] - clock()))


def test_it_ends_when_it_has_let_go_of_its_channel(workflow, queued, tick):
    ends(workflow, queued, tick, None)


def test_it_ends_before_a_lease_that_cannot_be_renewed_lapses(workflow, queued, tick, clock, monkeypatch):
    lapses = []

    def unreachable(*_, **__):
        raise ConnectionError("the table")

    def cut_off(run):
        lapses.append(workflow.store.alive_until(run, run.job["job_id"]))
        monkeypatch.setattr(workflow.store, "keep_alive", unreachable)
        clock.advance(direct_execution.NOT_RENEWED_SECONDS + 1)
    ends(workflow, queued, tick, cut_off)
    assert clock() < lapses[0]


def test_a_place_that_cannot_be_made_is_no_attempt(workflow, queued, tick, monkeypatch):
    def broken(folder, inside):
        queued.folders.append(folder.path)
        raise OSError("no such program")
    monkeypatch.setattr(sandbox, "start", broken)
    tick()
    over(queued, workflow)
    run = the_run(workflow)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("launch", "attempt_unavailable")


def test_what_cannot_be_kept_apart_is_not_run(workflow, queued, tick, monkeypatch, github):
    def fails(below=None):
        raise Blocked("isolation", "open_metadata")
    monkeypatch.setattr(sandbox, "check", fails)
    before = dict(github.branches)
    tick()
    run = the_run(workflow)
    assert run.state == BLOCKED and run.blocker["reason"] == "open_metadata"
    assert queued.asked == [] and github.branches == before


# --- what it may say -------------------------------------------------------------------


def conversation(queued, workflow, tick, tmp_path, script):
    """Run an untrusted side that writes lines of its own making. Return the answers it got."""
    heard = tmp_path / "heard"
    queued.plays = ("import json, sys\nfrom pathlib import Path\nanswers = []\n"
                    "def say(line):\n    sys.stdout.write(line); sys.stdout.flush()\n"
                    "    answers.append(json.loads(sys.stdin.readline() or 'null'))\n"
                    f"{script}\nPath({str(heard)!r}).write_text(json.dumps(answers))")
    tick()
    over(queued, workflow)
    return json.loads(heard.read_text())


def test_only_the_three_questions_are_answered(workflow, queued, tick, tmp_path):
    answers = conversation(queued, workflow, tick, tmp_path, """
for line in ('nonsense', '[]', '{}', '{"ask": 1}', '{"ask": "token"}', '{"ask": "token", "body": {}}',
             '{"ask": "result", "body": {"status": "blocked"}}', '[' * 100000, '{"ask": "job"}'):
    say(line + chr(10))""")
    assert [answer.get("error") for answer in answers] == [
        "bad_request", "bad_request", "bad_request", "bad_request", "bad_request", "not_found", "wrong_run_id",
        "bad_request", None]
    assert answers[-1]["job"]["job_id"] == the_run(workflow).job["job_id"]
    assert KEY not in json.dumps(answers)


def test_a_line_without_an_end_is_not_read_for_ever(workflow, queued, tick, tmp_path, monkeypatch):
    monkeypatch.setattr(direct_execution, "QUESTION_BYTES", 1000)
    assert conversation(queued, workflow, tick, tmp_path, """
sys.stdin = open('/dev/null')
say('x' * 1500)""") == [None]


def test_questions_come_to_an_end(workflow, queued, tick, tmp_path, monkeypatch):
    monkeypatch.setattr(direct_execution, "QUESTIONS", 3)
    queued.plays = ("import sys\nwhile True:\n    print('{}', flush=True)\n    if not sys.stdin.readline(): break\n")
    tick()
    over(queued, workflow)


def test_a_question_that_could_not_be_answered_may_be_asked_again(workflow, queued, tick, tmp_path, monkeypatch):
    lines = []
    monkeypatch.setattr(logs, "_sink", lambda event, facts: lines.append((event, facts)))
    held, failed = workflow.store.load, threading.Event()

    def load(*target):
        if threading.current_thread().name == "attempt-questions" and not failed.is_set():
            failed.set()
            raise ConnectionError("SECRET")
        return held(*target)
    monkeypatch.setattr(workflow.store, "load", load)
    answers = conversation(queued, workflow, tick, tmp_path, "for _ in range(2): say('{\"ask\": \"job\"}\\n')")
    assert answers[0] == {"error": "unavailable"} and "job" in answers[1]
    assert ("question_failed", "ConnectionError") in [(event, facts.get("error")) for event, facts in lines]
    assert "SECRET" not in str(lines)


# --- all of it for real, but the model and GitHub --------------------------------------


@real
def test_the_skill_s_session_in_the_real_sandbox(workflow, requester, tick, github, monkeypatch):
    """The SDK's own program, in the sandbox, with its way to the model and no other way anywhere."""
    looks = ("env; ls /app /repo; cat /proc/*/environ | tr '\\0' '\\n'; "
             "curl -s -m 5 -w 'metadata %{http_code}\\n' http://169.254.169.254/latest/meta-data/ ; "
             "curl -s -m 5 -w 'agent %{http_code}\\n' -x $http_proxy --noproxy '' http://127.0.0.1:8080/ping")
    finish = "echo done > {0}.txt && sed -i 's/- \\[ \\] {0} /- [X] {0} /' " + TASKS_MD
    api = FakeAnthropic([
        [("Bash", {"command": looks})],
        *[[("Bash", {"command": finish.format(task)})] for task in ("T001", "T002", "T003")],
        "All tasks are done."])

    def call(path, headers, body):
        connection = http.client.HTTPConnection("127.0.0.1", api.server.server_address[1], timeout=20)
        connection.request("POST", path, body, headers)
        return connection.getresponse(), connection
    monkeypatch.setattr(mediation.Model.__init__, "__defaults__", (call,))
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    executor = workflow.executor = direct_execution.Executor("claude-test-model", lambda: KEY, App(), beat=1)
    executor.workflow = workflow
    assert workflow.handle(ISSUE_REQUEST, requester).code == "queued"
    try:
        tick()
        assert executor.wait(90)
    finally:
        api.close()
    run = the_run(workflow)
    assert run.state == WATCHING and [commit["task_ids"] for commit in run.commits] == [["T001"], ["T002"], ["T003"]]
    assert set(api.keys) == {KEY}, "the key is put in outside"
    seen = "\n".join(text for _, text in api.calls[1].tool_results)
    assert "ANTHROPIC_BASE_URL" in seen and KEY not in seen and "AWS_" not in seen
    assert "metadata 000" in seen or "metadata 403" in seen
    assert "agent 403" in seen and "No such file" in seen


@pytest.mark.parametrize("denied", [f"/contents/{TASKS_MD}", f"GET /repos/{SLUG}/pulls?"])
def test_an_attempt_whose_work_may_not_be_published_is_over_and_nothing_is_called_done(
        workflow, queued, tick, github, notices, tmp_path, denied):
    github.fail(on=denied, status=403)
    assert tick()["advanced"] == 1
    over(queued, workflow)
    run = the_run(workflow)
    assert run.state == BLOCKED and run.blocker["reason"] == "denied" and run.pr is None
    assert github.open_pulls() == [] and notices.codes() == ["started", "blocked"]
    assert KEY not in (tmp_path / "holds").read_text() and "ghs_" not in (tmp_path / "holds").read_text()
