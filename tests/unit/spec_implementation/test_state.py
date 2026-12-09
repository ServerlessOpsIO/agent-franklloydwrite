"""The workflow's record of a run: one per target, one writer at a time."""

import json

import pytest

from common.spec_implementation import AWAITING_CONSENT, BLOCKED, IMPLEMENTING, QUEUED, WATCHING
from common.spec_implementation import state
from conftest import SLUG, SPEC_DIR


@pytest.fixture
def store(table, clock):
    return state.Store(table, clock)


def a_run(**more):
    return state.Run(repository_id=1001, spec_dir=SPEC_DIR, repository=SLUG,
                     requester_principal="slack:T1:U1", requester_github_user_id=101, **more)


def test_a_target_has_one_record(store):
    first = store.create(a_run())
    assert first.target_key == (1001, SPEC_DIR) and first.run_id and first.generation == 1
    with pytest.raises(state.Conflict):
        store.create(a_run())
    assert store.load(1001, SPEC_DIR).run_id == first.run_id
    assert store.load(1001, "specs/another") is None


def test_a_write_names_the_version_it_read(store):
    store.create(a_run())
    one, other = store.load(1001, SPEC_DIR), store.load(1001, SPEC_DIR)
    one.state = QUEUED
    store.save(one)
    other.state = BLOCKED
    with pytest.raises(state.Conflict):
        store.save(other)
    assert store.load(1001, SPEC_DIR).state == QUEUED
    assert other.version == 1  # the loser's copy is as it was read


def test_starting_a_finished_target_again_is_the_next_generation(store):
    old = store.create(a_run(state=BLOCKED))
    new = store.replace(old, a_run())
    assert new.generation == 2 and new.run_id != old.run_id
    assert store.load(1001, SPEC_DIR).run_id == new.run_id
    with pytest.raises(state.Conflict):
        store.replace(old, a_run())  # two requests cannot both replace it


def test_only_work_that_goes_on_by_itself_is_due(store, clock):
    run = store.create(a_run(state=AWAITING_CONSENT, due_at=clock() - 1))
    assert store.due(10) == ([], None)  # a run waiting for a person is never picked up by a tick
    run.state, run.due_at = WATCHING, clock() + 300
    store.save(run)
    assert store.due(10)[0] == []
    clock.advance(301)
    [found] = store.due(10)[0]
    assert found.run_id == run.run_id


def test_due_runs_come_in_bounded_pages(store, clock):
    for number in range(5):
        store.create(state.Run(repository_id=1001, spec_dir=f"specs/s{number}", state=QUEUED,
                               due_at=clock() - 10 + number))
    first, cursor = store.due(2)
    second, after = store.due(2, cursor)
    assert [run.spec_dir for run in first + second] == ["specs/s0", "specs/s1", "specs/s2", "specs/s3"]
    assert cursor is not None and after is not None
    store.set_cursor(after)
    assert store.cursor() == after
    store.set_cursor(None)
    assert store.cursor() is None


def test_one_worker_holds_a_run_until_its_lease_runs_out(store, clock):
    store.create(a_run(state=QUEUED))
    mine, theirs = store.load(1001, SPEC_DIR), store.load(1001, SPEC_DIR)
    assert store.claim(mine) == 1
    with pytest.raises(state.Conflict):
        store.claim(theirs)
    with pytest.raises(state.Conflict):
        store.claim(store.load(1001, SPEC_DIR))  # held, even when read afresh
    assert store.holds(mine)

    clock.advance(state.LEASE_SECONDS + 1)
    assert not store.holds(mine)  # a worker that ran too long finds out before it writes
    theirs = store.load(1001, SPEC_DIR)
    assert store.claim(theirs) == 2
    assert not store.holds(mine) and store.holds(theirs)
    assert store.release(mine) is False
    assert store.release(theirs) is True
    assert store.load(1001, SPEC_DIR).lease_until is None


def test_a_decision_is_for_one_gate_one_revision_and_one_use(store, clock):
    run = store.create(a_run(warning_revision="w1"))
    state.grant(run, state.OVERRIDE, "slack:T1:U1", "w1", clock())
    assert not state.granted(run, state.RESUME, "w1")       # consent to one gate is none to the other
    assert not state.granted(run, state.OVERRIDE, "w2")     # the facts changed since it was given
    assert not state.granted(run, state.OVERRIDE, None)
    assert state.consume(run, state.OVERRIDE, "w1", clock()) is True
    assert state.consume(run, state.OVERRIDE, "w1", clock()) is False  # used once
    state.grant(run, state.RESUME, "slack:T1:U2", "d1", clock())
    assert not state.granted(run, state.RESUME, "d1")       # given by someone who is not the requester
    store.save(run)
    assert store.load(1001, SPEC_DIR).override_decision["consumed_at"] == clock()


def test_a_result_is_taken_only_for_the_job_the_run_waits_on(store, clock):
    run = store.create(a_run(state=IMPLEMENTING))
    result = {"run_id": run.run_id, "generation": 1, "job_id": "j1", "lease_epoch": 3}
    with pytest.raises(state.Stale) as stale:
        store.accept(run, result)
    assert stale.value.reason == "no_job"
    run.job = {"job_id": "j1", "lease_epoch": 3, "expires_at": clock() + 60}
    assert store.accept(run, result) is run.job
    for change, reason in (({"run_id": "other"}, "wrong_run_id"), ({"generation": 2}, "wrong_generation"),
                           ({"job_id": "j0"}, "wrong_job"), ({"lease_epoch": 2}, "stale_lease")):
        with pytest.raises(state.Stale) as stale:
            store.accept(run, {**result, **change})
        assert stale.value.reason == reason
    clock.advance(61)
    with pytest.raises(state.Stale) as stale:
        store.accept(run, result)
    assert stale.value.reason == "expired"


def test_intents_are_kept_with_their_run_and_begun_once(store):
    run = store.create(a_run())
    intent = {"run_id": run.run_id, "action": "comment", "logical_step": "start", "state": "prepared"}
    store.put_intent(run, intent, new=True)
    with pytest.raises(state.Conflict):
        store.put_intent(run, dict(intent, version=0), new=True)
    intent["state"] = "confirmed"
    store.put_intent(run, intent)
    assert store.intent(run, "comment", "start")["state"] == "confirmed"
    assert [held["logical_step"] for held in store.intents(run)] == ["start"]
    store.drop_intent(run, "comment", "start")
    assert store.intents(run) == []


def test_nothing_secret_or_textual_has_a_place_in_a_run():
    words = {word for name in state.Run.__dataclass_fields__ for word in name.split("_")}
    for never in ("token", "secret", "body", "text", "prompt", "source", "diff"):
        assert never not in words, never


class _Refused(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class FakeDynamo:
    """Enough of DynamoDB's client for the table: it keeps items and honours the two conditions."""

    def __init__(self):
        self.items, self.puts = {}, []

    def get_item(self, TableName, Key, ConsistentRead):
        assert ConsistentRead is True
        found = self.items.get((Key["pk"]["S"], Key["sk"]["S"]))
        return {"Item": found} if found else {}

    def put_item(self, TableName, Item, **more):
        held = self.items.get((Item["pk"]["S"], Item["sk"]["S"]))
        condition = more.get("ConditionExpression")
        if condition == "attribute_not_exists(pk)" and held:
            raise _Refused()
        if condition == "#v = :v" and (held or {}).get("version") != more["ExpressionAttributeValues"][":v"]:
            raise _Refused()
        self.items[(Item["pk"]["S"], Item["sk"]["S"])] = Item
        self.puts.append(Item)

    def delete_item(self, TableName, Key):
        self.items.pop((Key["pk"]["S"], Key["sk"]["S"]), None)

    def query(self, TableName, **asked):
        values = asked["ExpressionAttributeValues"]
        if asked.get("IndexName") == "due":
            found = sorted((item for item in self.items.values() if "due" in item
                            and int(item["due_at"]["N"]) <= int(values[":t"]["N"])),
                           key=lambda item: int(item["due_at"]["N"]))
            return {"Items": found[:asked["Limit"]]}
        assert asked["ConsistentRead"] is True
        return {"Items": [item for (pk, sk), item in sorted(self.items.items())
                          if pk == values[":pk"]["S"] and sk.startswith(values[":sk"]["S"])]}


def test_the_table_in_dynamodb_keeps_the_same_rules(clock):
    client = FakeDynamo()
    store = state.Store(state.DynamoTable("runs", client), clock)
    run = store.create(a_run(state=QUEUED, due_at=clock() - 1))
    with pytest.raises(state.Conflict):
        store.create(a_run())
    stale = store.load(1001, SPEC_DIR)
    store.claim(run)
    with pytest.raises(state.Conflict):
        store.save(stale)
    [due] = store.due(10)[0]
    assert due.run_id == run.run_id and due.lease_epoch == 1

    run.state = BLOCKED
    store.save(run)
    assert "due" not in client.puts[-1] and "due_at" not in client.puts[-1]  # out of the index of due runs
    assert store.due(10)[0] == []
    assert json.loads(client.puts[-1]["doc"]["S"])["state"] == BLOCKED

    store.put_intent(run, {"run_id": run.run_id, "action": "ref", "logical_step": "1", "state": "prepared"},
                     new=True)
    assert [intent["action"] for intent in store.intents(run)] == ["ref"]
