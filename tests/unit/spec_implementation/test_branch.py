"""The implementation branch: its name, whose it is, and making it once."""

import pytest

from common.spec_implementation import Blocked
from common.spec_implementation import branch as branches
from common.spec_implementation import github as transport
from common.spec_implementation import journal as journals
from common.spec_implementation import state
from conftest import BOT, BRANCH, REPO, SLUG, SPEC_DIR


@pytest.fixture
def hub(app):
    return transport.GitHub(app, REPO)


@pytest.fixture
def store(table, clock):
    return state.Store(table, clock)


@pytest.fixture
def run(store, github):
    made = store.create(state.Run(repository_id=1001, spec_dir=SPEC_DIR, repository=SLUG,
                                  main_sha=github.branches["main"]))
    store.claim(made)
    return made


def prepared(store, hub, run):
    branches.prepare(journals.Journal(store), hub, run, BRANCH)
    return run


def held(run, hub, store):
    return branches.ownership(run, branches.discover(hub, BRANCH), store.intents(run), hub.bot)


def test_the_branch_is_named_after_the_issue_type_and_the_spec():
    assert branches.name("feature", "checkout-flow") == BRANCH
    assert branches.name("tech-debt-chore", "001-thing") == "tech-debt-chore/001-thing"


def test_nothing_under_the_name_is_nothing_to_resume(hub, run, store):
    found = branches.discover(hub, BRANCH)
    assert (found["head"], found["pulls"]) == (None, []) and not branches.exists(found)
    assert branches.ownership(None, found, []) == (branches.NONE, None)
    assert held(run, hub, store) == (branches.NONE, None)
    assert branches.summary(found) == {"branch": None, "pulls": []}


def test_the_branch_is_made_once_at_the_pinned_commit_and_recorded(hub, run, store, github):
    prepared(store, hub, run)
    assert github.branches[BRANCH] == run.main_sha
    assert run.branch == {"name": BRANCH, "starting_sha": run.main_sha, "recorded_head": run.main_sha,
                          "owner_run_id": run.run_id}
    before = github.writes()
    run.branch = None                    # the record was lost; the journal still knows
    prepared(store, hub, run)
    assert github.writes() == before and run.branch["recorded_head"] == run.main_sha
    assert held(run, hub, store) == (branches.OWNED, None)


def test_a_branch_made_while_the_answer_was_lost_is_found_and_not_made_twice(hub, run, store, github):
    github.fail(on=f"POST /repos/{SLUG}/git/refs", timeout=True, applied=True)
    prepared(store, hub, run)
    assert [path for _, path in github.changes()] == [f"/repos/{SLUG}/git/refs"]
    assert run.branch["recorded_head"] == github.branches[BRANCH]


def test_a_like_named_branch_someone_else_made_is_not_the_run_s(hub, run, store, github):
    theirs = github.push(BRANCH, {"src/theirs.py": "x = 1\n"})
    assert held(run, hub, store) == (branches.NOT_OWNED, "branch")
    assert branches.ownership(None, branches.discover(hub, BRANCH), []) == (branches.NOT_OWNED, "branch")
    with pytest.raises(Blocked) as stopped:
        prepared(store, hub, run)
    assert stopped.value.reason == "refused"  # GitHub would not make it: it is there
    assert github.branches[BRANCH] == theirs and run.branch is None


def test_a_branch_someone_made_at_another_commit_during_an_unconfirmed_write_stops_the_run(hub, run, store, github):
    github.fail(on=f"POST /repos/{SLUG}/git/refs", timeout=True)   # the write did not arrive
    github.fail(on=f"GET /repos/{SLUG}/git/ref/heads/{BRANCH}", status=503)
    with pytest.raises(journals.Unconfirmed):
        prepared(store, hub, run)
    github.push(BRANCH, {"src/theirs.py": "x = 1\n"})
    with pytest.raises(Blocked) as stopped:
        prepared(store, hub, run)
    assert (stopped.value.step, stopped.value.reason) == ("branch", "diverged")


def test_the_run_s_branch_moved_by_someone_else_has_diverged(hub, run, store, github):
    prepared(store, hub, run)
    github.push(BRANCH, {"src/elsewhere.py": "x = 1\n"}, author="someone-else")
    assert held(run, hub, store) == (branches.DIVERGED, "branch")
    with pytest.raises(Blocked) as stopped:
        branches.reconcile(run, hub, store.intents(run))
    assert (stopped.value.step, stopped.value.reason) == ("branch", "diverged")
    assert run.branch["recorded_head"] == run.main_sha  # the record is not moved to their commit


def test_a_move_of_its_own_that_the_record_missed_is_taken_up(hub, run, store, github):
    prepared(store, hub, run)
    ours = github.push(BRANCH, {"src/cart.py": "TOTAL = 1\n"}, author=BOT)
    assert held(run, hub, store)[0] == branches.DIVERGED  # nothing says it is the run's
    store.put_intent(run, {"run_id": run.run_id, "action": branches.REF, "logical_step": branches.ref_step(1),
                           "expected_head": ours, "remote_id": None, "state": journals.PREPARED}, new=True)
    assert branches.reconcile(run, hub, store.intents(run)) == ours and run.branch["recorded_head"] == ours

    # Once the record has that commit, an older move is not where the branch may be.
    run.commits.append({"sha": ours})
    later = github.push(BRANCH, {"src/cart.py": "TOTAL = 2\n"}, author="someone-else")
    assert later != ours and held(run, hub, store)[0] == branches.DIVERGED


def test_a_pull_request_the_run_did_not_open_is_not_the_run_s(hub, run, store, github):
    prepared(store, hub, run)
    github.add_pull(31, head=BRANCH, user="someone-else")
    found = branches.discover(hub, BRANCH)
    assert branches.summary(found) == {"branch": BRANCH, "pulls": [f"https://github.com/{SLUG}/pull/31"]}
    assert held(run, hub, store) == (branches.NOT_OWNED, "pull_request")
    run.pr = {"number": 31}
    assert held(run, hub, store) == (branches.OWNED, None)


def test_what_was_found_has_a_revision_that_changes_when_it_does(hub, run, store, github):
    prepared(store, hub, run)
    first = branches.discover(hub, BRANCH)["revision"]
    assert branches.discover(hub, BRANCH)["revision"] == first
    github.add_pull(31, head=BRANCH)
    second = branches.discover(hub, BRANCH)["revision"]
    github.push(BRANCH, {"a.txt": "a\n"})
    assert len({first, second, branches.discover(hub, BRANCH)["revision"]}) == 3
