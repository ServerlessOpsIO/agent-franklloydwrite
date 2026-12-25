"""One attempt at a job, against a stand-in for the coordinator.

The skill is played by a function, except in the last tests, which run the
real Claude Agent SDK against a scripted model to show that the checkout's own
command is what gets loaded and started.
"""

import asyncio
import base64
import hashlib
import json

import pytest

from common.spec_implementation import jobs
from attempt import checkpoint, work
from test_attempt_checkpoint import archive

SPEC_DIR = "specs/checkout-flow"
BRANCH = "feature/checkout-flow"
TASKS = "# Tasks\n\n- [ ] T001 The total\n- [ ] T002 The receipt\n"
SKILL = "---\nname: speckit-implement\ndescription: Implement the tasks.\n---\nDo the tasks.\n"
FILES = {"README.md": "# A shop\n", "src/cart.py": "TOTAL = 0\n", f"{SPEC_DIR}/tasks.md": TASKS,
         jobs.SKILL_PATHS[0]: SKILL}
PARENT = "a" * 40
WAYS = ("http://127.0.0.1:1001", "http://127.0.0.1:1002")  # to the model, and out


class Coordinator:
    """The other end of the attempt's channel: it is asked on a line and answers on a line."""

    def __init__(self, clock, files=None, mode="implementation", scope=None, planned=("T001", "T002")):
        self.clock = clock
        self.files = dict(FILES if files is None else files)
        self.job = {"version": 1, "job_id": "job-1", "run_id": "run-1", "generation": 1, "lease_epoch": 3,
                    "repository": "ExampleOrg/shop", "spec_dir": SPEC_DIR, "branch": BRANCH,
                    "command": "/speckit-implement", "mode": mode, "checkout_sha": PARENT,
                    "scope": dict(scope or {}), "planned_task_ids": list(planned),
                    "expires_at": clock() + jobs.JOB_SECONDS, "expected_parent": PARENT,
                    "max_artifact_bytes": 100_000, "invoked": False, "acks": []}
        self.calls = []        # what was asked, in order
        self.invocations = []
        self.results = []      # every result body, in order
        self.published = []    # (task IDs, {path: text or None}) of every acknowledged unit
        self.acknowledge = True
        self.answers = []      # scripted answers to the next results, before the usual one
        self.busy = 0          # how many questions are not taken first
        self.gone = False      # the agent closed the channel
        self.line = ""

    # --- the channel ---

    def write(self, line):
        assert line.endswith("\n") and "\n" not in line[:-1], "a question is one line"
        asked = json.loads(line)
        assert set(asked) == {"ask", "body"}
        self.calls.append(asked["ask"])
        if self.busy:
            self.busy -= 1
            answer = {"error": "busy"}
        else:
            answer = self.route(asked["ask"], asked["body"])
        self.line = "" if self.gone else json.dumps(answer) + "\n"

    def flush(self):
        pass

    def readline(self):
        return self.line

    # --- the coordinator ---

    def route(self, what, asked):
        if what == "job":
            return {"job": self.job}
        if what == "invoked":
            self.invocations.append(asked)
            self.job["invoked"] = True
            return {"recorded": True}
        assert what == "result"
        self.results.append(asked)
        if self.answers:
            return self.answers.pop(0)
        if asked["status"] == "blocked":
            return {"ack": {"job_id": "job-1", "blocked": True}}
        if not self.acknowledge:
            return {"ack": None}
        changes = {}
        if asked["changes"]:
            changes = {entry["path"]: None if entry.get("delete") else base64.b64decode(entry["content"]).decode()
                       for entry in json.loads(asked["changes"])["changes"]}
        self.published.append((asked["task_ids"], changes))
        return {"ack": {"job_id": "job-1", "sha": f"{len(self.published):040x}", "task_ids": asked["task_ids"],
                        "parent": asked["expected_parent"], "status": asked["status"],
                        "order": len(self.published)}}


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def clock():
    return Clock()


def mark(root, *tasks):
    path = root / SPEC_DIR / "tasks.md"
    text = path.read_text()
    for task in tasks:
        text = text.replace(f"- [ ] {task}", f"- [X] {task}")
    path.write_text(text)


def skill(*steps, answers=True, fails=None):
    """Play the skill: each step changes the checkout, and counts as one tool use."""
    async def session(job, root, environment, model, started, after_tool):
        session.seen = {"job": job, "environment": environment, "model": model, "root": root}
        if answers:
            await started()
        for step in steps:
            step(root)
            if await after_tool():
                session.held = True
                return work.Outcome(loaded=True)
        return work.Outcome(loaded=True, error=fails)
    session.held = False
    return session


def go(coordinator, clock, session, tmp_path):
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / work.ARCHIVE).write_bytes(archive(coordinator.files))
    door = work.Door(coordinator, coordinator, sleep=clock.sleep, clock=clock)
    return asyncio.run(work.run(door, "claude-test-model", tmp_path, WAYS, session=session, clock=clock))


def total(root):
    (root / "src/cart.py").write_text("TOTAL = 1\n")
    mark(root, "T001")


def receipt(root):
    (root / "src/receipt.py").write_text("RECEIPT = True\n")
    mark(root, "T002")


# --- the work ---------------------------------------------------------------------


def test_each_finished_task_group_is_handed_over_and_acknowledged_before_the_next(coordinator_factory, clock, tmp_path):
    coordinator = coordinator_factory()
    order = []

    def then_receipt(root):
        order.append(len(coordinator.published))  # what was published when the second task began
        receipt(root)

    assert go(coordinator, clock, skill(total, then_receipt), tmp_path) == 0
    assert order == [1]
    first, second, last = coordinator.results
    assert (first["status"], first["task_ids"], first["expected_parent"]) == ("checkpoint", ["T001"], PARENT)
    assert (second["status"], second["task_ids"]) == ("checkpoint", ["T002"])
    assert second["expected_parent"] == f"{1:040x}"  # the commit the coordinator made of the first
    assert (last["status"], last["task_ids"], last["changes"]) == ("validated_complete", [], None)
    assert last["validation"] == {"passed": True} and last["expected_parent"] == f"{2:040x}"
    assert coordinator.published[0] == (["T001"], {
        "src/cart.py": "TOTAL = 1\n", f"{SPEC_DIR}/tasks.md": TASKS.replace("[ ] T001", "[X] T001")})
    assert set(coordinator.published[1][1]) == {"src/receipt.py", f"{SPEC_DIR}/tasks.md"}
    for result in coordinator.results:
        assert (result["job_id"], result["run_id"], result["generation"], result["lease_epoch"]) == (
            "job-1", "run-1", 1, 3)
        assert result["invocation"] == coordinator.invocations[0]["invocation"]


def test_the_command_is_started_as_itself_and_reported_with_where_it_came_from(coordinator_factory, clock, tmp_path):
    coordinator = coordinator_factory()
    session = skill(total, receipt)
    go(coordinator, clock, session, tmp_path)
    [told] = coordinator.invocations
    assert told == {"invocation": {
        "command": "/speckit-implement", "skill_path": jobs.SKILL_PATHS[0], "invoked": True,
        "skill_digest": hashlib.sha256(SKILL.encode()).hexdigest()}}
    assert coordinator.calls.index("invoked") < coordinator.calls.index("result")
    environment = session.seen["environment"]
    assert environment["ANTHROPIC_BASE_URL"] == WAYS[0] and session.seen["model"] == "claude-test-model"
    assert environment["ANTHROPIC_API_KEY"] == work.NO_KEY  # the key is not on this side
    assert environment["HTTPS_PROXY"] == environment["https_proxy"] == WAYS[1]
    assert environment["NO_PROXY"] == environment["no_proxy"] == "127.0.0.1,localhost"
    assert (environment["SPECIFY_FEATURE"], environment["SPECIFY_FEATURE_DIRECTORY"]) == ("checkout-flow", SPEC_DIR)
    assert not [name for name in environment if name.startswith(("AWS_", "GITHUB", "GH_"))]
    told = work.arguments(session.seen["job"])
    assert SPEC_DIR in told and BRANCH in told


def test_without_the_command_in_the_checkout_nothing_is_run(coordinator_factory, clock, tmp_path):
    files = {path: text for path, text in FILES.items() if path != jobs.SKILL_PATHS[0]}
    files[".claude/skills/specify-implement/SKILL.md"] = SKILL.replace("speckit", "specify")
    coordinator = coordinator_factory(files=files)
    session = skill(total)
    assert go(coordinator, clock, session, tmp_path) == 2
    assert not hasattr(session, "seen") and coordinator.invocations == []
    [result] = coordinator.results
    assert (result["status"], result["blocker"], result["invocation"]) == (
        "blocked", {"step": "invoke", "reason": "skill_missing"}, None)


def test_a_unit_that_is_not_acknowledged_holds_the_skill_and_ends_the_job(coordinator_factory, clock, tmp_path):
    coordinator = coordinator_factory()
    coordinator.acknowledge = False
    session = skill(total, receipt)
    assert go(coordinator, clock, session, tmp_path) == 2
    assert session.held
    statuses = [result["status"] for result in coordinator.results]
    assert statuses[-1] == "blocked" and set(statuses[:-1]) == {"checkpoint"}
    assert {tuple(result["task_ids"]) for result in coordinator.results[:-1]} == {("T001",)}  # never the second task
    assert coordinator.results[-1]["blocker"] == {"step": "publish", "reason": "no_acknowledgement"}
    assert coordinator.published == []


@pytest.mark.parametrize("change", [
    {"job_id": "another-job"}, {"parent": "f" * 40}, {"status": "validated_complete"}, {"sha": "main"}, {"sha": None},
])
def test_an_acknowledgement_that_is_not_this_unit_s_is_not_built_on(coordinator_factory, clock, tmp_path, change):
    coordinator = coordinator_factory()
    ack = {"job_id": "job-1", "sha": "1" * 40, "task_ids": ["T001"], "parent": coordinator.job["expected_parent"],
           "status": "checkpoint", "order": 1, **change}
    coordinator.answers = [{"ack": ack}]
    session = skill(total, receipt)
    assert go(coordinator, clock, session, tmp_path) == 2
    assert session.held
    first, last = coordinator.results
    assert first["task_ids"] == ["T001"]  # and the second task was never handed over
    assert last["blocker"] == {"step": "publish", "reason": "wrong_acknowledgement"}


def test_a_question_that_was_not_taken_is_asked_again(coordinator_factory, clock, tmp_path):
    coordinator = coordinator_factory()
    coordinator.busy = 2
    assert go(coordinator, clock, skill(total, receipt), tmp_path) == 0
    assert len(coordinator.published) == 3


def test_a_run_the_coordinator_stopped_is_left_alone(coordinator_factory, clock, tmp_path):
    coordinator = coordinator_factory()
    coordinator.answers = [{"error": "blocked", "blocker": {"step": "publish", "reason": "diverged"}}]
    session = skill(total, receipt)
    assert go(coordinator, clock, session, tmp_path) == 0
    assert session.held and len(coordinator.results) == 1  # nothing more is said for a job that is over


def test_a_skill_that_ends_with_tasks_undone_is_a_blocker_not_completion(coordinator_factory, clock, tmp_path):
    coordinator = coordinator_factory()
    assert go(coordinator, clock, skill(total), tmp_path) == 2
    assert [result["status"] for result in coordinator.results] == ["checkpoint", "blocked"]
    assert coordinator.results[-1]["blocker"] == {"step": "validate", "reason": "tasks_unfinished"}
    assert coordinator.results[-1]["invocation"]["invoked"] is True


def test_a_spec_without_tasks_is_reported_as_the_missing_prerequisite(coordinator_factory, clock, tmp_path):
    files = {path: text for path, text in FILES.items() if not path.endswith("tasks.md")}
    coordinator = coordinator_factory(files=files, planned=())
    assert go(coordinator, clock, skill(), tmp_path) == 2
    assert coordinator.results[-1]["blocker"] == {"step": "prerequisites", "reason": "tasks_missing"}


def test_a_session_that_fails_or_never_starts_the_command_is_a_blocker(coordinator_factory, clock, tmp_path):
    failed = coordinator_factory()
    assert go(failed, clock, skill(total, fails="authentication_failed"), tmp_path / "a") == 2
    assert failed.results[-1]["blocker"] == {"step": "session", "reason": "authentication_failed"}

    silent = coordinator_factory()
    assert go(silent, clock, skill(answers=False, fails="rate limited!"), tmp_path / "b") == 2
    [result] = silent.results
    assert result["blocker"] == {"step": "invoke", "reason": "rate_limited"} and result["invocation"] is None

    async def not_loaded(job, root, environment, model, started, after_tool):
        return work.Outcome(loaded=False)
    unloaded = coordinator_factory()
    assert go(unloaded, clock, not_loaded, tmp_path / "c") == 2
    assert unloaded.results[-1]["blocker"] == {"step": "invoke", "reason": "command_not_loaded"}


def test_a_change_to_a_workflow_file_stops_the_work_and_is_not_handed_over(coordinator_factory, clock, tmp_path):
    def workflow_file(root):
        (root / ".github/workflows").mkdir(parents=True)
        (root / ".github/workflows/ci.yml").write_text("on: push\n")
        mark(root, "T001")
    coordinator = coordinator_factory()
    assert go(coordinator, clock, skill(workflow_file, receipt), tmp_path) == 2
    [result] = coordinator.results
    assert result["blocker"] == {"step": "checkpoint", "reason": "workflow_file"} and result["changes"] is None


def test_a_job_whose_time_is_nearly_up_stops_and_says_so(coordinator_factory, clock, tmp_path):
    def slowly(root):
        clock.sleep(jobs.JOB_SECONDS)
        total(root)
    coordinator = coordinator_factory()
    assert go(coordinator, clock, skill(slowly, receipt), tmp_path) == 2
    assert coordinator.results[-1]["blocker"] == {"step": "session", "reason": "time_limit"}
    assert coordinator.published == []


def test_a_correction_is_one_unit_for_the_check_or_comment_it_was_asked_for(coordinator_factory, clock, tmp_path):
    def fix(root):
        (root / "src/cart.py").write_text("TOTAL = 2\n")
    coordinator = coordinator_factory(mode="ci_correction", scope={"reference": "check:unit-tests", "check": "unit-tests"})
    session = skill(fix)
    assert go(coordinator, clock, session, tmp_path) == 0
    [result] = coordinator.results
    assert (result["status"], result["reference"], result["task_ids"]) == (
        "validated_complete", "check:unit-tests", [])
    assert coordinator.published == [([], {"src/cart.py": "TOTAL = 2\n"})]
    assert "unit-tests" in work.arguments(session.seen["job"])

    nothing = coordinator_factory(mode="review_correction", scope={"reference": "comment:55", "directive": "Rename it."})
    assert go(nothing, clock, skill(), tmp_path / "again") == 2
    assert nothing.results[-1]["blocker"] == {"step": "validate", "reason": "nothing_changed"}
    assert nothing.results[-1]["reference"] == "comment:55"


@pytest.mark.parametrize("error, reported", [
    ("finished", None), ("wrong_job", None), ("discarded", None), ("expired", None),  # nobody is waiting for more
    ("too_large", {"step": "checkpoint", "reason": "too_large"}),                     # refused, and it can be said
    ("busy", {"step": "publish", "reason": "no_acknowledgement"}),                    # never taken, all this time
])
def test_a_unit_that_is_refused_ends_the_attempt(coordinator_factory, clock, tmp_path, error, reported):
    coordinator = coordinator_factory()
    coordinator.answers = [{"error": error}] * (200 if error == "busy" else 1)
    session = skill(total, receipt)
    before = clock()
    go(coordinator, clock, session, tmp_path)
    assert session.held and coordinator.published == []
    assert clock() - before <= work.ACK_SECONDS + work.ASK_SECONDS
    blockers = [result["blocker"] for result in coordinator.results if result["status"] == "blocked"]
    assert blockers[:1] == ([reported] if reported else [])


def test_an_agent_that_let_go_ends_the_attempt(coordinator_factory, clock, tmp_path):
    coordinator = coordinator_factory()

    def let_go(root):
        coordinator.gone = True
        total(root)
    session = skill(let_go, receipt)
    assert go(coordinator, clock, session, tmp_path) == 0
    assert session.held and len(coordinator.results) == 1


def test_without_its_checkout_an_attempt_says_so(coordinator_factory, clock, tmp_path):
    coordinator = coordinator_factory()
    door = work.Door(coordinator, coordinator, sleep=clock.sleep, clock=clock)
    assert asyncio.run(work.run(door, "claude-test-model", tmp_path, WAYS, session=skill(), clock=clock)) == 2
    assert coordinator.results[-1]["blocker"] == {"step": "checkout", "reason": "checkout_unavailable"}


def test_a_job_that_is_not_this_attempt_s_does_nothing(coordinator_factory, clock, tmp_path):
    coordinator = coordinator_factory()
    coordinator.route = lambda what, asked: {"error": "wrong_job"}
    session = skill(total)
    assert go(coordinator, clock, session, tmp_path) == 1
    assert coordinator.calls == ["job"] and not hasattr(session, "seen")


def test_a_result_is_what_the_coordinator_s_contract_accepts(coordinator_factory, clock, tmp_path):
    coordinator = coordinator_factory()
    go(coordinator, clock, skill(total, receipt), tmp_path)
    job = dict(coordinator.job, skill={"path": jobs.SKILL_PATHS[0], "digest": hashlib.sha256(SKILL.encode()).hexdigest()},
               invoked={"at": 1})
    for body in coordinator.results:
        assert jobs.result(job, body)["status"] == body["status"]
    assert jobs.invocation(job, coordinator.invocations[0]["invocation"])["command"] == "/speckit-implement"


@pytest.fixture
def coordinator_factory(clock):
    return lambda **more: Coordinator(clock, **more)


# --- with the real SDK ------------------------------------------------------------


def checkout(tmp_path, files=FILES):
    root = checkpoint.extract(archive(files), tmp_path / "checkout")
    checkpoint.prepare(root, BRANCH)
    return root


def sdk(api, root, job):
    seen = {"started": 0, "tools": 0}

    async def started():
        seen["started"] += 1

    async def after_tool():
        seen["tools"] += 1
        return False

    environment = {"ANTHROPIC_BASE_URL": api.url, "ANTHROPIC_API_KEY": work.NO_KEY}
    seen["outcome"] = asyncio.run(work.sdk_session(job, root, environment, "claude-test-model", started, after_tool))
    return seen


def test_the_sdk_loads_the_checkout_s_own_command_and_runs_it(api, clock, tmp_path):
    root = checkout(tmp_path)
    api.script = [
        [("Write", {"file_path": str(root / "src/receipt.py"), "content": "RECEIPT = True\n"})],
        "All tasks are done.",
    ]
    seen = sdk(api, root, Coordinator(clock).job)
    assert seen["outcome"] == work.Outcome(loaded=True) and seen["started"] == 1 and seen["tools"] == 1
    assert (root / "src/receipt.py").read_text() == "RECEIPT = True\n"
    # What the model was sent is the checkout's own skill, with the job's bounds as its arguments.
    sent = "\n".join(api.calls[0].said)
    assert "Do the tasks." in sent and SPEC_DIR in sent and BRANCH in sent
    assert set(api.keys) == {work.NO_KEY}
    offered = set(api.calls[0].tools)
    assert {"Read", "Write", "Edit", "Bash"} <= offered and not {"WebFetch", "WebSearch"} & offered


def test_the_sdk_runs_nothing_when_the_command_is_not_in_the_checkout(api, clock, tmp_path):
    files = {path: text for path, text in FILES.items() if path != jobs.SKILL_PATHS[0]}
    files[".claude/skills/specify-implement/SKILL.md"] = SKILL.replace("speckit", "specify")
    seen = sdk(api, checkout(tmp_path, files), Coordinator(clock).job)
    assert seen["outcome"] == work.Outcome(loaded=False) and seen["started"] == 0
    assert api.calls == []  # the model was never asked to do something else instead
