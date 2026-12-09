"""Reading which checks a base branch requires, and what was reported for a commit."""

import pytest

from conftest import SLUG

ACTIONS = 15368
NOW = 1_800_000_000.0


@pytest.fixture
def hub(workflow):
    return workflow.hub(SLUG)


@pytest.fixture
def head(github):
    return github.push("feature/x", {"src/x.py": "X = 1\n"})


def observe(hub, github, head, merge=None):
    from common.spec_implementation import checks
    pull = {"base": {"ref": "main"}, "merge_commit_sha": merge}
    return checks.observe(hub, pull, head, NOW)


def test_rules_and_the_branchs_own_protection_are_both_what_is_required(hub, github):
    from common.spec_implementation import checks
    github.require("build", app_id=ACTIONS)
    github.require("lint")
    github.require("deploy/preview", classic=True, app_id=77)
    github.require("legacy", classic=True, app_id=-1)
    assert checks.required(hub) == {"build": [ACTIONS], "lint": [None], "deploy/preview": [77], "legacy": [None]}


def test_nothing_required_is_a_fact_that_was_read(hub, github, head):
    seen = observe(hub, github, head)
    assert (seen["state"], seen["required_contexts"], seen["outcomes"]) == ("none", [], {})
    assert seen["head"] == head and seen["observed_at"] == NOW and seen["test_merge_sha"] is None


@pytest.mark.parametrize("conclusion, outcome", [
    (None, "pending"), ("success", "pass"), ("neutral", "pass"), ("skipped", "pass"), ("failure", "fail"),
    ("timed_out", "fail"), ("cancelled", "fail"), ("action_required", "fail"),
])
def test_a_check_run_is_passed_pending_or_failed(hub, github, head, conclusion, outcome):
    github.require("build", app_id=ACTIONS)
    github.check(head, "build", conclusion)
    seen = observe(hub, github, head)
    assert seen["outcomes"] == {"build": outcome} and seen["state"] == outcome
    assert seen["source_ids"] == {"build": ACTIONS}


@pytest.mark.parametrize("state, outcome", [("pending", "pending"), ("success", "pass"), ("failure", "fail"),
                                            ("error", "fail")])
def test_a_status_answers_a_check_that_names_no_source(hub, github, head, state, outcome):
    github.require("ci/legacy")
    github.status(head, "ci/legacy", state)
    seen = observe(hub, github, head)
    assert seen["outcomes"] == {"ci/legacy": outcome} and seen["source_ids"] == {}


def test_a_check_nobody_reported_is_pending_and_one_failure_fails_the_whole(hub, github, head):
    github.require("build")
    github.require("lint")
    github.check(head, "build", "success")
    assert observe(hub, github, head)["state"] == "pending"
    github.check(head, "lint", "failure")
    seen = observe(hub, github, head)
    assert seen["state"] == "fail" and seen["outcomes"] == {"build": "pass", "lint": "fail"}
    from common.spec_implementation import checks
    assert checks.failing(seen) == ["lint"] and not checks.satisfied(seen)


def test_the_same_name_from_another_source_is_not_the_required_check(hub, github, head):
    github.require("build", app_id=ACTIONS)
    github.check(head, "build", "success", app_id=999)
    github.status(head, "build", "success")
    assert observe(hub, github, head)["outcomes"] == {"build": "pending"}


def test_a_name_reported_as_a_run_and_as_a_status_must_pass_as_both(hub, github, head):
    github.require("build")
    github.check(head, "build", "success")
    github.status(head, "build", "failure")
    assert observe(hub, github, head)["outcomes"] == {"build": "fail"}


def test_another_commits_results_say_nothing_of_this_one(hub, github, head):
    github.require("build")
    github.check(github.branches["main"], "build", "success")
    assert observe(hub, github, head)["state"] == "pending"


def test_the_test_merge_answers_only_for_the_head_it_merges(hub, github, head):
    github.require("ci/merge")
    main = github.branches["main"]
    other = github._commit({}, [main, main], "merge", "github")
    github.status(other, "ci/merge", "success")
    assert observe(hub, github, head, merge=other)["state"] == "pending"

    merge = github._commit({}, [main, head], "merge", "github")
    github.status(merge, "ci/merge", "success")
    seen = observe(hub, github, head, merge=merge)
    assert seen["state"] == "pass" and seen["test_merge_sha"] == merge


def test_a_result_on_the_head_is_not_overridden_by_the_test_merge(hub, github, head):
    github.require("build")
    github.check(head, "build", "failure")
    merge = github._commit({}, [github.branches["main"], head], "merge", "github")
    github.check(merge, "build", "success")
    seen = observe(hub, github, head, merge=merge)
    assert seen["state"] == "fail" and seen["test_merge_sha"] is None


def test_failures_of_checks_that_are_not_required_are_listed_apart(hub, github, head):
    github.require("build")
    github.check(head, "build", "success")
    github.check(head, "lint", "failure")
    github.status(head, "coverage", "error")
    github.check(head, "docs", "success")
    seen = observe(hub, github, head)
    assert seen["state"] == "pass" and seen["optional_failures"] == ["coverage", "lint"]


@pytest.mark.parametrize("unreadable", ["/rules/branches/main", f"/repos/{SLUG}/branches/main", "/check-runs",
                                        "/status"])
@pytest.mark.parametrize("status", [403, 404])
def test_what_cannot_be_read_is_neither_passed_nor_none(hub, github, head, unreadable, status):
    from common.spec_implementation import checks
    github.fail(f"GET {unreadable}" if unreadable.startswith("/repos") else unreadable, status=status, times=5)
    with pytest.raises(checks.Unobservable):
        observe(hub, github, head)


def test_github_being_down_is_not_a_verdict(hub, github, head):
    from common.spec_implementation import checks
    from common.spec_implementation.github import Unavailable
    github.fail("/rules/branches/main", status=503)
    with pytest.raises(Unavailable):
        observe(hub, github, head)
    assert observe(hub, github, head)["state"] == checks.NONE
