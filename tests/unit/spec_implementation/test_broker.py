"""The runner's one door: a token for one job, and four requests."""

import hashlib

import pytest

from common.spec_implementation import (Blocked, IMPLEMENTING, MODE_CI_CORRECTION, MODE_IMPLEMENTATION,
                                        TARGET_SKILL)
from common.spec_implementation import broker as brokers
from common.spec_implementation import jobs, state
from conftest import (BRANCH, FakeRunner, SKILL, SKILL_PATH, SLUG, SPEC_DIR, artifact, blocked, checkpoint,
                      complete)

SECRET = b"broker-secret-for-tests"


class Coordinator:
    """Stands in for the coordinator: it keeps what the broker hands it."""

    def __init__(self, store, artifacts, clock):
        self.store, self.artifacts, self.clock, self.secret = store, artifacts, clock, SECRET
        self.started, self.results, self.failing = [], [], None

    def invoked(self, run, job):
        self.started.append(job["job_id"])

    def result(self, run, job, result):
        assert self.store.holds(run), "a result is handled by the worker that holds the run"
        if self.failing:
            raise self.failing
        self.results.append(result)
        return {"job_id": job["job_id"], "status": result["status"], "sha": "f" * 40}


@pytest.fixture
def coordinator(table, artifacts, clock):
    return Coordinator(state.Store(table, clock), artifacts, clock)


@pytest.fixture
def broker(coordinator):
    return brokers.Broker(coordinator)


@pytest.fixture
def run(coordinator, github, clock):
    main = github.branches["main"]
    held = coordinator.store.create(state.Run(
        repository_id=1001, spec_dir=SPEC_DIR, repository=SLUG, state=IMPLEMENTING,
        planned_task_ids=["T001", "T002", "T003"],
        branch={"name": BRANCH, "starting_sha": main, "recorded_head": main}))
    return give_job(coordinator, held, github, clock)


def give_job(coordinator, run, github, clock, mode=MODE_IMPLEMENTATION, scope=None):
    skill = {"path": SKILL_PATH, "digest": hashlib.sha256(SKILL.encode()).hexdigest()}
    run.job = jobs.issue(run, mode, github.branches["main"], skill, clock(), scope=scope)
    return coordinator.store.save(run)


@pytest.fixture
def runner(github, broker, run):
    played = FakeRunner(github, lambda: broker)
    played.launch(run.job, brokers.token(SECRET, run, run.job))
    return played


def test_a_runner_is_told_its_job_and_nothing_that_could_publish(runner, run, github):
    job = runner.job()
    assert job["command"] == TARGET_SKILL == "/specify-implement"
    assert (job["mode"], job["branch"], job["spec_dir"]) == ("implementation", BRANCH, SPEC_DIR)
    assert job["checkout_sha"] == job["expected_parent"] == github.branches["main"]
    assert (job["run_id"], job["generation"], job["lease_epoch"]) == (run.run_id, 1, run.lease_epoch)
    assert job["checkout_url"].startswith("https://artifacts.test/GET/jobs/")
    shown = repr(job).lower()
    for never in ("token", "secret", "ghs_", "private", "aws_"):
        assert never not in shown, never


@pytest.mark.parametrize("change", [
    lambda held: "", lambda held: None, lambda held: held[:-1] + ("0" if held[-1] != "0" else "1"),
    lambda held: "e30." + held.split(".")[1], lambda held: held.split(".")[0],
])
def test_a_token_that_is_not_the_job_s_opens_nothing(broker, runner, change):
    status, answer = broker.handle("GET", "/job", change(runner.launched[-1]), None)
    assert (status, answer) == (401, {"error": "unauthorized"})


def test_a_token_signed_with_another_secret_opens_nothing(broker, run):
    forged = brokers.token(b"another-secret", run, run.job)
    assert broker.handle("GET", "/job", forged, None)[0] == 401


def test_a_token_stops_working_when_its_job_expires(broker, runner, clock):
    clock.advance(jobs.JOB_SECONDS + 1)
    assert broker.handle("GET", "/job", runner.launched[-1], None) == (401, {"error": "expired"})


def test_a_runner_that_was_replaced_can_do_nothing(broker, runner, coordinator, run, github, clock):
    old = runner.launched[-1]
    give_job(coordinator, coordinator.store.again(run), github, clock)
    for method, path, body in (("GET", "/job", None), ("POST", "/result", {}), ("POST", "/artifact", {"name": "a"})):
        assert broker.handle(method, path, old, body) == (409, {"error": "wrong_job"})


def test_a_finished_job_takes_nothing_more(broker, runner, coordinator, run):
    held = coordinator.store.again(run)
    held.job["finished"] = True
    coordinator.store.save(held)
    assert broker.handle("GET", "/job", runner.launched[-1], None) == (409, {"error": "finished"})


def test_unknown_requests_and_bodies_that_are_not_objects_are_refused(broker, runner):
    held = runner.launched[-1]
    assert broker.handle("GET", "/runs", held, None) == (404, {"error": "not_found"})
    assert broker.handle("DELETE", "/job", held, None) == (404, {"error": "not_found"})
    assert broker.handle("POST", "/result", held, "text") == (400, {"error": "bad_request"})


def test_an_artifact_is_put_under_the_job_and_their_number_is_bounded(broker, runner, run, monkeypatch):
    held = runner.launched[-1]
    status, where = broker.handle("POST", "/artifact", held, {"name": "checkpoint-1.json"})
    assert status == 200 and where["key"] == f"jobs/{run.job['job_id']}/checkpoint-1.json"
    assert where["url"].startswith("https://artifacts.test/PUT/") and where["max_bytes"] == jobs.MAX_ARTIFACT_BYTES
    for name in ("../other-job/x", "a/b", "", ".hidden", "x" * 200, 7):
        assert broker.handle("POST", "/artifact", held, {"name": name}) == (400, {"error": "bad_name"})
    monkeypatch.setattr(jobs, "MAX_ARTIFACTS", 2)
    assert broker.handle("POST", "/artifact", held, {"name": "b"})[0] == 200
    assert broker.handle("POST", "/artifact", held, {"name": "c"}) == (429, {"error": "too_many_artifacts"})


def test_the_start_of_the_command_is_recorded_once_with_what_was_started(runner, coordinator, run, github):
    assert runner.invoke() == (200, {"recorded": True})
    assert runner.invoke() == (200, {"recorded": True})
    held = coordinator.store.again(run)
    [evidence] = held.invocations
    assert evidence["command"] == "/specify-implement" and evidence["mode"] == "implementation"
    assert evidence["skill_path"] == SKILL_PATH and evidence["checkout_sha"] == github.branches["main"]
    assert evidence["branch"] == BRANCH and evidence["job_id"] == run.job["job_id"]
    assert coordinator.started == [run.job["job_id"]]


@pytest.mark.parametrize("change, reason", [
    ({"command": "/speckit-implement"}, "wrong_command"),   # a like-named command is not the command
    ({"command": "specify-implement"}, "wrong_command"),
    ({"invoked": False}, "not_invoked"),
    ({"skill_path": ".claude/skills/speckit-implement/SKILL.md"}, "wrong_skill"),
    ({"skill_digest": "0" * 64}, "wrong_skill_digest"),     # not the file that was pinned
])
def test_a_start_of_anything_but_the_pinned_command_is_not_a_start(broker, runner, coordinator, run, change, reason):
    claimed = {"command": "/specify-implement", "skill_path": SKILL_PATH, "invoked": True,
               "skill_digest": hashlib.sha256(SKILL.encode()).hexdigest(), **change}
    answer = broker.handle("POST", "/invoked", runner.launched[-1],
                           {"job_id": run.job["job_id"], "invocation": claimed})
    assert answer == (400, {"error": reason})
    assert coordinator.store.again(run).invocations == [] and coordinator.started == []


def test_a_result_is_handed_on_and_acknowledged(runner, coordinator, run):
    runner.will(checkpoint(["T001"], {"src/cart.py": "TOTAL = 1\n"}), complete())
    answers = runner.run()
    assert [status for status, _ in answers] == [200, 200, 200]
    assert answers[1][1]["ack"]["sha"] == "f" * 40
    first, last = coordinator.results
    assert (first["status"], first["task_ids"]) == ("checkpoint", ["T001"])
    assert first["artifact"]["key"].startswith(f"jobs/{run.job['job_id']}/")
    assert last["status"] == "validated_complete"
    assert coordinator.store.again(run).lease_until is None  # the run is given up afterwards


def test_work_is_not_taken_from_a_command_that_was_never_started(runner, coordinator):
    runner.will(checkpoint(["T001"], {"src/cart.py": "TOTAL = 1\n"}))
    assert runner.step() == (400, {"error": "not_invoked"})
    assert coordinator.results == []


def test_a_blocker_met_before_the_command_could_start_is_taken(runner, coordinator):
    runner.skill_present = False
    status, answer = runner.invoke()
    assert status == 200
    [result] = coordinator.results
    assert result["status"] == "blocked" and result["blocker"] == {"step": "invoke", "reason": "skill_missing"}


@pytest.mark.parametrize("override, reason", [
    ({"lease_epoch": 99}, "stale_lease"), ({"generation": 7}, "wrong_generation"),
    ({"run_id": "another"}, "wrong_run_id"), ({"job_id": "another"}, "wrong_job"),
])
def test_a_result_with_numbers_that_are_not_the_job_s_is_stale(runner, coordinator, override, reason):
    runner.invoke()
    runner.will(checkpoint(["T001"], {"src/cart.py": "TOTAL = 1\n"}, override=override))
    assert runner.step() == (409, {"error": reason})
    assert coordinator.results == []


@pytest.mark.parametrize("override, reason", [
    ({"version": 2}, "wrong_version"), ({"status": "done"}, "wrong_status"),
    ({"task_ids": ["T001", "T001"]}, "bad_task_ids"), ({"task_ids": ["everything"]}, "bad_task_ids"),
    ({"expected_parent": "main"}, "bad_parent"), ({"validation": None}, "no_validation"),
    ({"validation": {"passed": "yes"}}, "no_validation"), ({"artifact": None}, "no_artifact"),
    ({"artifact": {"key": "jobs/another-job/x.json", "digest": "0" * 64}}, "foreign_artifact"),
    ({"artifact": {"key": "x", "digest": "short"}}, "bad_artifact"),
    ({"reference": {"check": "build"}}, "wrong_scope"),
    ({"invocation": {"command": "/speckit-implement", "invoked": True}}, "wrong_command"),
])
def test_a_result_that_is_not_of_the_contract_s_shape_is_refused(runner, coordinator, override, reason):
    runner.invoke()
    runner.will(checkpoint(["T001"], {"src/cart.py": "TOTAL = 1\n"}, override=override))
    assert runner.step() == (400, {"error": reason})
    assert coordinator.results == []


def test_a_blocker_is_a_step_and_a_reason_and_no_more(runner, coordinator):
    runner.invoke()
    runner.will(blocked("validate", "tests_failed"), blocked("Validate", "the tests failed, see log"))
    assert runner.step()[0] == 200
    assert coordinator.results[0]["blocker"] == {"step": "validate", "reason": "tests_failed"}
    assert runner.step() == (400, {"error": "bad_blocker"})


def test_a_correction_must_be_for_the_check_or_comment_the_job_was_given(broker, coordinator, run, github, clock):
    scope = {"reference": {"check": "build"}}
    held = give_job(coordinator, coordinator.store.again(run), github, clock, MODE_CI_CORRECTION, scope)
    runner = FakeRunner(github, lambda: broker)
    runner.launch(held.job, brokers.token(SECRET, held, held.job))
    runner.invoke()
    assert coordinator.store.again(run).invocations[-1]["mode"] == "ci_correction"
    assert coordinator.store.again(run).invocations[-1]["reference"] == {"check": "build"}
    runner.will(checkpoint([], {"src/cart.py": "TOTAL = 2\n"}, reference={"check": "lint"}),
                checkpoint([], {"src/cart.py": "TOTAL = 2\n"}, reference=None),
                checkpoint([], {"src/cart.py": "TOTAL = 2\n"}))
    assert runner.step() == (400, {"error": "wrong_scope"})
    assert runner.step() == (400, {"error": "wrong_scope"})
    assert runner.step()[0] == 200


def test_while_another_worker_has_the_run_the_runner_is_told_to_ask_again(runner, coordinator, run):
    runner.invoke()
    coordinator.store.claim(coordinator.store.again(run))
    runner.will(complete())
    assert runner.step() == (423, {"error": "busy"})
    assert coordinator.results == []


def test_a_result_the_coordinator_stops_on_is_answered_with_the_blocker(runner, coordinator, run):
    runner.invoke()
    coordinator.failing = Blocked("push", "refused", why="cannot_write")
    runner.will(checkpoint(["T001"], {"src/cart.py": "TOTAL = 1\n"}))
    status, answer = runner.step()
    assert status == 409 and answer["blocker"] == {"step": "push", "reason": "refused", "detail": {"why": "cannot_write"}}
    assert coordinator.store.again(run).lease_until is None


def test_proposed_changes_are_read_only_when_they_are_what_was_said(broker, artifacts, run, monkeypatch):
    data = artifact({"src/cart.py": "TOTAL = 1\n"})
    key = f"jobs/{run.job['job_id']}/c.json"
    artifacts.put(key, data)
    good = {"artifact": {"key": key, "digest": hashlib.sha256(data).hexdigest()}}
    assert broker.proposed(run.job, good) == data
    assert broker.proposed(run.job, {"artifact": None}) is None
    for held, reason in (
            ({"key": key, "digest": "0" * 64}, "artifact_digest_mismatch"),
            ({"key": f"jobs/{run.job['job_id']}/missing.json", "digest": "0" * 64}, "artifact_missing_or_too_large"),
            ({"key": "jobs/another/c.json", "digest": "0" * 64}, "foreign_artifact")):
        with pytest.raises(jobs.Rejected) as rejected:
            broker.proposed(run.job, {"artifact": held})
        assert rejected.value.reason == reason
    monkeypatch.setattr(jobs, "MAX_ARTIFACT_BYTES", 10)
    with pytest.raises(jobs.Rejected):
        broker.proposed(run.job, good)


class FakeS3:
    def __init__(self):
        self.objects, self.reads = {}, []

    def put_object(self, Bucket, Key, Body, ServerSideEncryption):
        self.objects[Key] = Body

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise KeyError(Key)
        return {"ContentLength": len(self.objects[Key])}

    def get_object(self, Bucket, Key):
        import io
        self.reads.append(Key)
        return {"Body": io.BytesIO(self.objects[Key])}

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        return f"https://s3.test/{operation}/{Params['Bucket']}/{Params['Key']}?{ExpiresIn}"


def test_the_bucket_gives_addresses_and_never_reads_more_than_it_was_allowed():
    client = FakeS3()
    held = brokers.S3Artifacts("jobs-bucket", client)
    held.put("jobs/j/a.json", b"0123456789")
    assert held.size("jobs/j/a.json") == 10 and held.size("jobs/j/none") is None
    assert held.get("jobs/j/a.json", 10) == b"0123456789"
    assert held.get("jobs/j/a.json", 9) is None and held.get("jobs/j/none", 9) is None
    assert client.reads == ["jobs/j/a.json"]  # one too large is not fetched at all
    assert held.url("jobs/j/a.json", "PUT", 900) == "https://s3.test/put_object/jobs-bucket/jobs/j/a.json?900"
    assert held.url("jobs/j/a.json", "GET", 60).startswith("https://s3.test/get_object/")
