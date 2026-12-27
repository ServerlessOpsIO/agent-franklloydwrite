"""Opening the issue, resolving the target, the two Plan checks, and the boundary with the runner.

SC-001 and SC-002 of spec 002: an issue and its spec resolve to the same work
from either side, only a Plan with both checks passing starts unaided, and
every missing or unreadable item is given a reason before the requester is
asked anything.

SC-004 of spec 004: the one issue a request names is opened first, by itself.
One that does not open stops there, with nothing else read and nothing begun.

A person asks by the issue. The spec's side (`BY_SPEC`) is the same look-up
begun from the spec: both find the same work or the same conflict.
"""

from types import SimpleNamespace

import pytest

from common.spec_implementation import BLOCKED, IMPLEMENTING, QUEUED, READY
from common.spec_implementation import evidence as evidences
from common.spec_implementation import github as transport
from common.spec_implementation import jobs, resolve
from conftest import (BOT, BRANCH, ERROR_TEXT, ISSUE, ORG, PLAN_PULL, REPO, SKILL_PATH, SLUG, SPEC,
                      SPEC_DIR, FakeGitHub, Owners, blocked, checkpoint, complete, first_group, go_on, planned,
                      second_group, send, taken, work_on)

SPEC_MD = f"{SPEC_DIR}/spec.md"
BY_ISSUE = resolve.Request(ORG, REPO, issue_number=ISSUE)
BY_SPEC = resolve.Request(ORG, REPO, spec_dir=SPEC_DIR)
SIDES = [BY_ISSUE, BY_SPEC]


@pytest.fixture
def hub(app):
    return transport.GitHub(app, SLUG)


def the_run(workflow):
    return workflow.store.load(1001, SPEC_DIR)


def resolved(hub, request):
    return resolve.resolve(hub, request)


def unresolved(hub, request):
    with pytest.raises(resolve.Unresolved) as failed:
        resolved(hub, request)
    return failed.value.reason


# --- opening the issue first (spec 004) -----------------------------------------


DISCOVERY = ["", "/git/ref/heads/main", "/issues", "/issues/comments"]  # how the wider reading begins


def stopped(workflow, github, tick, outcome, temporary):
    """The issue did not open: said so, in one of two ways, and nothing was read after it or begun."""
    assert outcome.code == "issue_not_opened", outcome
    assert outcome.detail == {"issue": ISSUE, "temporary": temporary}
    said = outcome.text.lower()
    assert f"could not open issue #{ISSUE}" in said and ERROR_TEXT.lower() not in said
    for claim in ("no issue", "does not exist", "not exist", "not found", "is not an issue", "there is no"):
        assert claim not in said
    assert ("try again" in said) == temporary
    assert the_run(workflow) is None and github.writes() == []
    reads = github.reads()
    tick()
    assert github.reads() == reads and workflow.runner.launched == [] and the_run(workflow) is None
    return reads


def test_the_issue_is_opened_by_itself_before_anything_else_is_read(workflow, requester, github):
    assert work_on(workflow, requester).code == "queued"
    asked = github.asked()
    # The app sets itself up, reads that one issue, and only then begins the wider reading.
    assert asked[:3] == [f"GET /repos/{SLUG}/installation", "POST /app/installations/4242/access_tokens",
                         f"GET /repos/{SLUG}/issues/{ISSUE}"]
    assert github.reads()[:5] == [f"/issues/{ISSUE}"] + DISCOVERY
    assert github.reads().count(f"/issues/{ISSUE}") == 1  # once: it is not asked for again
    assert set(github.token_requests[0]["permissions"].values()) <= {"read", "write"}


@pytest.mark.parametrize("failure", [
    {"status": 404},
    {"status": 403},                                             # an ordinary refusal
    {"status": 401},
    {"status": 410},
    {"status": 301, "headers": {"location": "https://api.github.com/elsewhere"}},
    {"timeout": True},                                           # no answer at all
], ids=["404", "403", "401", "410", "moved", "no answer"])
def test_an_issue_that_does_not_open_stops_the_request_and_nothing_is_said_of_whether_it_exists(
        workflow, requester, github, tick, failure):
    github.fail(on=f"GET /repos/{SLUG}/issues/{ISSUE}", **failure)
    reads = stopped(workflow, github, tick, work_on(workflow, requester), temporary=False)
    assert reads == [f"/issues/{ISSUE}"]  # one try, and no second


@pytest.mark.parametrize("failure", [
    {"status": 503},                                             # and no Retry-After
    {"status": 500},
    {"status": 502, "headers": {"retry-after": "30"}},
    {"status": 429},
    {"status": 429, "headers": {"retry-after": "60"}},
    {"status": 403, "headers": {"x-ratelimit-remaining": "0"}},  # a rate limit, said as a refusal
    {"status": 403, "headers": {"retry-after": "60"}},
], ids=["503", "500", "502", "429", "429 with wait", "primary limit", "secondary limit"])
def test_only_what_github_itself_calls_temporary_gets_the_advice_to_try_again(
        workflow, requester, github, tick, failure):
    github.fail(on=f"GET /repos/{SLUG}/issues/{ISSUE}", **failure)
    reads = stopped(workflow, github, tick, work_on(workflow, requester), temporary=True)
    assert reads == [f"/issues/{ISSUE}"]  # it is advice to the person: nothing is tried again here


@pytest.mark.parametrize("on, failure, temporary", [
    ("/installation", {"status": 503}, True),
    ("/installation", {"status": 429}, True),
    ("/installation", {"status": 403, "headers": {"x-ratelimit-remaining": "0"}}, True),
    ("/access_tokens", {"status": 502}, True),
    ("/installation", {"status": 404}, False),                   # not installed there, or not to be seen
    ("/installation", {"status": 403}, False),
    ("/installation", {"timeout": True}, False),
    ("/access_tokens", {"status": 422}, False),
    ("/access_tokens", {"timeout": True}, False),
], ids=["installation 503", "installation 429", "installation limit", "token 502", "installation 404",
        "installation 403", "installation no answer", "token 422", "token no answer"])
def test_the_app_failing_to_set_itself_up_is_the_issue_not_opening(workflow, requester, github, tick, on, failure,
                                                                  temporary):
    github.fail(on=on, **failure)
    reads = stopped(workflow, github, tick, work_on(workflow, requester), temporary=temporary)
    assert reads == []  # the issue was never reached, and nothing was looked at without the app


def issue_json(github, **changes):
    found = github._issue_json(github.issues[ISSUE])
    found.update(changes)
    return {name: value for name, value in found.items() if value is not ...}


@pytest.mark.parametrize("answer", [
    lambda hub: issue_json(hub, id=...),                         # the pair the tasks name: no ID, the right number
    lambda hub: issue_json(hub, id=None),
    lambda hub: issue_json(hub, id="5007"),
    lambda hub: issue_json(hub, id=0),
    lambda hub: issue_json(hub, id=True),
    lambda hub: issue_json(hub, number=ISSUE + 1),               # another issue than the one asked for
    lambda hub: issue_json(hub, number=str(ISSUE)),
    lambda hub: issue_json(hub, number=...),
    lambda hub: issue_json(hub, pull_request={"url": "https://api.github.com/x"}),
    lambda hub: [issue_json(hub)],
    lambda hub: "an issue",
    lambda hub: None,
], ids=["no id", "null id", "text id", "zero id", "true id", "other number", "text number", "no number",
        "a pull request", "a list", "text", "nothing"])
def test_an_answer_that_is_not_the_issue_asked_for_is_not_an_opened_issue(workflow, requester, github, tick, answer):
    github.answer(f"GET /repos/{SLUG}/issues/{ISSUE}", answer(github))
    reads = stopped(workflow, github, tick, work_on(workflow, requester), temporary=False)
    assert reads == [f"/issues/{ISSUE}"]


def test_the_same_answer_with_its_id_is_an_opened_issue(workflow, requester, github):
    github.answer(f"GET /repos/{SLUG}/issues/{ISSUE}", issue_json(github))
    assert work_on(workflow, requester).code == "queued"


def test_a_pull_request_reached_through_an_issue_s_address_is_not_opened(workflow, requester, github, tick):
    outcome = work_on(workflow, requester, PLAN_PULL)
    assert outcome.code == "issue_not_opened" and outcome.detail == {"issue": PLAN_PULL, "temporary": False}
    assert "pull request" not in outcome.text.lower()
    assert github.reads() == [f"/issues/{PLAN_PULL}"] and workflow.store.table.items == {}
    tick()
    assert workflow.runner.launched == [] and github.writes() == []


def test_an_issue_that_opened_and_is_then_not_in_the_list_fails_the_same_way(workflow, requester, github, tick):
    # It opens, and the walk of all issues that follows does not have it.
    listed = [github._issue_json(issue) for number, issue in github.issues.items() if number != ISSUE]
    github.answer(f"GET /repos/{SLUG}/issues", listed)
    outcome = work_on(workflow, requester)
    stopped(workflow, github, tick, outcome, temporary=False)
    assert github.reads().count(f"/issues/{ISSUE}") == 1  # no second look at it


def test_what_stops_a_request_after_the_issue_opened_is_said_as_it_was(workflow, requester, github, tick):
    # GitHub fails later, in the wider reading: that is its own answer, as before.
    github.fail(on=f"GET /repos/{SLUG}/issues/comments", status=503, times=50)
    outcome = work_on(workflow, requester)
    assert outcome.code == "unresolved" and outcome.detail["reason"] == "unavailable"
    assert github.reads()[0] == f"/issues/{ISSUE}" and the_run(workflow) is None
    tick()
    assert workflow.runner.launched == [] and github.writes() == []


def test_a_yes_is_for_a_run_and_opens_no_issue_first(workflow, requester, github, tick):
    started(workflow, requester, tick)
    stop_work(workflow, tick)
    assert work_on(workflow, requester).code == "awaiting_consent"
    before = github.reads()
    assert go_on(workflow, requester).code == "queued"
    after = github.reads()[len(before):]
    assert after[0] == "" and f"/issues/{ISSUE}" not in after  # the run's own reading, from the repository on


@pytest.fixture
def lines():
    """Every line the workflow logs during the test, as (event, facts)."""
    from common.spec_implementation import logs
    kept, before = [], logs._sink
    logs.use(lambda event, facts: kept.append((event, facts)))
    yield kept
    logs.use(before)


def test_an_issue_that_does_not_open_is_logged_by_outcome_and_never_by_what_github_said(
        workflow, requester, github, lines):
    github.fail(on=f"GET /repos/{SLUG}/issues/{ISSUE}", status=503)      # the read of the issue
    work_on(workflow, requester)
    github.fail(on=f"GET /repos/{SLUG}/issues/{ISSUE}", status=403)
    work_on(workflow, requester)
    workflow._hubs.clear()
    workflow.app._tokens.clear()
    github.fail(on="/installation", status=500)                          # the app setting itself up
    work_on(workflow, requester)
    assert lines == [
        ("issue_opening", {"outcome": "temporarily_unavailable", "why": "unavailable"}),
        ("asked", {"kind": "request", "code": "issue_not_opened"}),
        ("issue_opening", {"outcome": "not_opened", "why": "forbidden"}),
        ("asked", {"kind": "request", "code": "issue_not_opened"}),
        ("issue_opening", {"outcome": "temporarily_unavailable", "why": "unavailable"}),
        ("asked", {"kind": "request", "code": "issue_not_opened"}),
    ]
    for never in (ERROR_TEXT, "github.com", "ghs_"):
        assert never not in repr(lines)


# --- resolving ----------------------------------------------------------------


@pytest.mark.parametrize("text", SIDES, ids=["by issue", "by spec"])
def test_both_entries_resolve_to_the_same_work(hub, github, text):
    target = resolved(hub, text)
    spec, issue = target.spec, target.issue
    assert (spec.repository_id, spec.repository_slug, spec.spec_dir, spec.basename) == (1001, SLUG, SPEC_DIR, SPEC)
    assert spec.main_sha == github.branches["main"] and spec.related_issue == ISSUE
    assert (issue.repository_id, issue.issue_id, issue.issue_number) == (1001, 5000 + ISSUE, ISSUE)
    assert issue.issue_url == f"https://github.com/{SLUG}/issues/{ISSUE}"
    assert (issue.native_type, issue.normalized_type) == ("Feature", "feature")
    assert issue.spec_references == [SPEC_DIR] and issue.linked_pr_ids == [PLAN_PULL]


@pytest.mark.parametrize("text", SIDES, ids=["by issue", "by spec"])
@pytest.mark.parametrize("direction", ["issue names the spec", "spec names the issue"])
def test_a_reference_in_either_direction_is_enough(hub, github, text, direction):
    if direction == "issue names the spec":
        github.push("main", {SPEC_MD: "# Checkout flow\n"})
    else:
        github.issues[ISSUE]["body"] = f"Build the checkout.\n\nPlan: https://github.com/{SLUG}/pull/{PLAN_PULL}\n"
    target = resolved(hub, text)
    assert (target.spec.spec_dir, target.issue.issue_number) == (SPEC_DIR, ISSUE)


def test_a_reference_can_be_a_link_or_sit_in_a_comment(hub, github):
    github.issues[ISSUE]["body"] = "Build the checkout."
    github.push("main", {SPEC_MD: "# Checkout flow\n"})
    github.add_comment(ISSUE, f"The spec is at https://github.com/{SLUG}/tree/main/{SPEC_DIR}/spec.md")
    assert resolved(hub, BY_ISSUE).spec.spec_dir == SPEC_DIR
    assert resolved(hub, BY_SPEC).issue.issue_number == ISSUE


def test_what_is_only_mentioned_in_passing_establishes_nothing(hub, github):
    github.issues[ISSUE]["body"] = "Build the checkout."
    github.push("main", {SPEC_MD: f"# Checkout flow\n\nSee also #{ISSUE} and #12 for background.\n"})
    github.add_issue(12, body="An unrelated issue that talks about the checkout flow.")
    github.add_comment(ISSUE, f"Other repositories have https://github.com/AnotherOrg/shop/tree/main/{SPEC_DIR}")
    assert unresolved(hub, BY_SPEC) == "no_related_issue"
    assert unresolved(hub, BY_ISSUE) == "no_spec_reference"


@pytest.mark.parametrize("text", SIDES, ids=["by issue", "by spec"])
def test_references_that_disagree_are_a_conflict_when_the_spec_records_no_issue(hub, github, text):
    github.push("main", {SPEC_MD: "# Checkout flow\n"})
    github.add_issue(12, body=f"Also about {SPEC_DIR}.")
    assert unresolved(hub, text) == "conflicting_issues"


def test_a_spec_that_names_another_issue_is_a_conflict(hub, github):
    github.add_issue(12, body="Something else.")
    github.push("main", {SPEC_MD: "# Checkout flow\n\n**Related Issue**: #12\n"})
    assert unresolved(hub, BY_ISSUE) == "conflicting_issues"


@pytest.mark.parametrize("text", SIDES, ids=["by issue", "by spec"])
def test_an_issue_that_names_two_specs_is_a_conflict(hub, github, text):
    github.push("main", {"specs/returns/spec.md": "# Returns\n"})
    github.add_comment(ISSUE, "This also covers specs/returns.")
    assert unresolved(hub, text) == "conflicting_specs"


def test_another_spec_that_claims_the_issue_is_a_conflict(hub, github):
    github.push("main", {"specs/returns/spec.md": f"# Returns\n\nRelated Issue: #{ISSUE}\n"})
    assert unresolved(hub, BY_ISSUE) == "conflicting_specs"


@pytest.mark.parametrize("request_, reason", [
    # An issue that was asked for and is not in the list is not looked for again, and not called missing.
    (resolve.Request(ORG, REPO, issue_number=999), "issue_not_opened"),
    (resolve.Request(ORG, REPO, issue_number=PLAN_PULL), "issue_not_opened"),
    (resolve.Request(ORG, REPO, spec_dir="specs/nothing-here"), "spec_not_found"),
])
def test_a_target_that_is_not_there_is_named(hub, github, request_, reason):
    assert unresolved(hub, request_) == reason
    assert not any(read.startswith("/issues/") and read[8:].isdigit() for read in github.reads())


def test_a_spec_whose_issue_is_not_an_issue_still_says_which(hub, github):
    # The spec's side: what the spec points at is looked at and named.
    github.push("main", {SPEC_MD: f"# Checkout flow\n\nRelated Issue: #{PLAN_PULL}\n"})
    github.issues[ISSUE]["body"] = "Build the checkout."
    assert unresolved(hub, BY_SPEC) == "not_an_issue"
    github.push("main", {SPEC_MD: "# Checkout flow\n\nRelated Issue: #999\n"})
    assert unresolved(hub, BY_SPEC) == "issue_not_found"


@pytest.mark.parametrize("failing", [
    f"/repos/{SLUG}/issues?", f"/repos/{SLUG}/issues/comments", f"/contents/specs?",
    f"/repos/{SLUG}/git/ref/heads/main", f"/contents/{SPEC_DIR}/spec.md", f"/repos/{SLUG}/issues/{ISSUE}/timeline",
    "page=2",
])
@pytest.mark.parametrize("text", SIDES, ids=["by issue", "by spec"])
def test_a_discovery_that_could_not_be_finished_establishes_nothing(hub, github, text, failing):
    for number in range(100, 230):
        github.add_issue(number, body="")  # enough issues that the walk has a second page
    github.fail(on=failing, status=503, times=50)
    assert unresolved(hub, text) == "unavailable"


@pytest.mark.parametrize("native, reason", [(None, "no_issue_type"), ("???", "invalid_issue_type"),
                                           ("---", "invalid_issue_type")])
def test_an_issue_without_a_usable_native_type_is_not_resolved(hub, github, native, reason):
    github.issues[ISSUE]["type"] = {"name": native} if native else None
    assert unresolved(hub, BY_ISSUE) == reason


@pytest.mark.parametrize("native, segment", [
    ("Feature", "feature"), ("Bug", "bug"), ("Feature Request", "feature-request"),
    ("Tech  Debt / Chore", "tech-debt-chore"), ("  Task_item ", "task-item"),
])
def test_the_native_type_becomes_the_branch_s_first_part(workflow, requester, github, native, segment):
    github.issues[ISSUE]["type"] = {"name": native}
    outcome = work_on(workflow, requester)
    assert outcome.detail["branch"] == f"{segment}/{SPEC}"


def test_a_label_is_not_a_type(hub, github):
    github.issues[ISSUE]["type"] = None
    github.issues[ISSUE]["labels"] = [{"name": "feature"}]
    assert unresolved(hub, BY_ISSUE) == "no_issue_type"


def test_an_unresolved_target_stops(workflow, requester, github, tick):
    github.push("main", {SPEC_MD: "# Checkout flow\n"})
    github.add_issue(12, body=f"Also about {SPEC_DIR}.")
    outcome = work_on(workflow, requester)
    assert outcome.code == "unresolved" and outcome.detail["reason"] == "conflicting_issues"
    assert outcome.detail["issues"] == [ISSUE, 12]
    assert "#12" in outcome.text
    assert go_on(workflow, requester).code == "not_outstanding"
    tick()
    assert the_run(workflow) is None and github.writes() == [] and workflow.runner.launched == []


# --- the four places a spec is found in (spec 008, FR-012) ----------------------

RETURNS = "specs/returns"
CATALOG = "apiVersion: backstage.io/v1alpha1\nkind: Resource\nmetadata:\n  annotations:\n    {}\n"


def catalog(number):
    return CATALOG.format(f"serverlessops.io/spec-issue: '{number}'")


def unnamed(github):
    """Leave no record of which spec the issue is for. The Plan's pull request is not linked either."""
    github.issues[ISSUE]["body"] = "Build the checkout."
    github.push("main", {SPEC_MD: "# Checkout flow\n", "specs/returns/spec.md": "# Returns\n"})


def on_the_issue(github, spec=SPEC_DIR):
    github.add_comment(ISSUE, f"The spec is {spec}.")


def in_the_spec(github, spec=SPEC_DIR):
    github.push("main", {f"{spec}/spec.md": f"# A spec\n\nRelated Issue: #{ISSUE}\n"})


def in_the_catalog(github, spec=SPEC_DIR):
    github.push("main", {f"{spec}/catalog-info.yaml": catalog(ISSUE)})


def by_pull_request(github, spec=SPEC_DIR, number=60, **more):
    given = {"head": "spec/" + spec.rsplit("/", 1)[1], "merged": True, "files": [f"{spec}/spec.md", "mkdocs.yml"]}
    github.add_pull(number, **{**given, **more})
    github.link(ISSUE, number)


SOURCES = {"issue": on_the_issue, "related_issue": in_the_spec, "catalog": in_the_catalog, "pull_request": by_pull_request}


@pytest.mark.parametrize("source", SOURCES)
def test_any_one_of_the_four_is_enough(hub, github, source):
    unnamed(github)
    SOURCES[source](github)
    assert resolved(hub, BY_ISSUE).spec.spec_dir == SPEC_DIR


def test_all_four_together_agree(hub, github):
    unnamed(github)
    for name in SOURCES.values():
        name(github)
    assert resolved(hub, BY_ISSUE).spec.spec_dir == SPEC_DIR


@pytest.mark.parametrize("one, other", [(a, b) for a in SOURCES for b in SOURCES if a != b])
def test_any_two_that_disagree_stop_the_request_and_both_specs_are_named_with_their_source(
        workflow, requester, github, tick, one, other):
    unnamed(github)
    SOURCES[one](github, SPEC_DIR)
    SOURCES[other](github, RETURNS)
    outcome = work_on(workflow, requester)
    assert outcome.code == "unresolved" and outcome.detail["reason"] == "conflicting_specs"
    assert outcome.detail["specs"] == [SPEC, "returns"]
    assert outcome.detail["sources"] == {SPEC: [one], "returns": [other]}
    said = {"issue": "the issue names it", "related_issue": "`Related Issue` line", "catalog": "catalog entry",
            "pull_request": "pull request"}
    here, there = outcome.text.index(f"`{SPEC_DIR}`"), outcome.text.index(f"`{RETURNS}`")
    assert here < outcome.text.index(said[one], here) < there < outcome.text.index(said[other], there)
    tick()
    assert the_run(workflow) is None and github.writes() == [] and workflow.runner.launched == []


@pytest.mark.parametrize("another", [
    lambda hub: hub.add_issue(12, body=f"About {SPEC_DIR}."),
    lambda hub: (hub.add_issue(12), hub.push("main", {SPEC_MD: "# A spec\n\nRelated Issue: #12\n"})),
    lambda hub: hub.push("main", {f"{SPEC_DIR}/catalog-info.yaml": catalog(12)}),
], ids=["issue", "related_issue", "catalog"])
def test_a_spec_that_belongs_to_another_issue_too_stops_the_request(hub, github, another):
    unnamed(github)
    on_the_issue(github)
    another(github)
    with pytest.raises(resolve.Unresolved) as failed:
        resolved(hub, BY_ISSUE)
    assert failed.value.reason == "conflicting_issues" and failed.value.detail["issues"] == [ISSUE, 12]


# What the spec's own files on main record about its issue, in one of the two places or in both.
RECORDS = {
    "related_issue": lambda hub, number: hub.push("main", {SPEC_MD: f"# A spec\n\nRelated Issue: #{number}\n"}),
    "catalog": lambda hub, number: hub.push("main", {f"{SPEC_DIR}/catalog-info.yaml": catalog(number)}),
}


@pytest.mark.parametrize("where", ["in its text", "in a comment"])
@pytest.mark.parametrize("record", RECORDS)
def test_a_mention_in_another_issue_does_not_count_when_the_spec_records_its_own(hub, github, record, where):
    unnamed(github)
    RECORDS[record](github, ISSUE)
    github.add_issue(12, body=f"Spec: {SPEC_DIR}" if where == "in its text" else "Research.")
    if where == "in a comment":
        github.add_comment(12, f"As in {SPEC_DIR}.")
    for side in SIDES:
        target = resolved(hub, side)
        assert (target.spec.spec_dir, target.issue.issue_number) == (SPEC_DIR, ISSUE)


@pytest.mark.parametrize("record", RECORDS)
def test_an_issue_that_only_mentions_a_spec_of_another_issue_is_refused(workflow, requester, github, tick, record):
    unnamed(github)
    on_the_issue(github)
    github.add_issue(12, body="The issue the spec is for.")
    RECORDS[record](github, 12)
    outcome = work_on(workflow, requester)
    assert outcome.code == "unresolved" and outcome.detail["reason"] == "conflicting_issues"
    assert outcome.detail["issues"] == [ISSUE, 12]
    tick()
    assert the_run(workflow) is None and github.writes() == [] and workflow.runner.launched == []


def test_a_spec_whose_own_files_record_two_issues_is_a_conflict_for_both(hub, github):
    github.add_issue(12, body="Another issue.")
    RECORDS["related_issue"](github, ISSUE)
    RECORDS["catalog"](github, 12)
    for number in (ISSUE, 12):
        assert unresolved(hub, resolve.Request(ORG, REPO, issue_number=number)) == "conflicting_issues"


def test_the_pull_requests_of_another_issue_are_not_looked_at(hub, github):
    github.add_issue(12, body="Another issue.")
    github.add_pull(61, head="spec/checkout-flow", merged=True, files=[f"{SPEC_DIR}/spec.md"])
    github.link(12, 61)
    assert resolved(hub, BY_ISSUE).spec.spec_dir == SPEC_DIR
    assert "/issues/12/timeline" not in github.reads() and "/pulls/61" not in github.reads()


@pytest.mark.parametrize("head", ["spec/checkout-flow", "plan/checkout-flow"])
def test_a_spec_or_plan_pull_request_that_changed_two_specs_is_a_conflict(hub, github, head):
    unnamed(github)
    by_pull_request(github, head=head, files=[f"{SPEC_DIR}/spec.md", f"{RETURNS}/spec.md"])
    assert unresolved(hub, BY_ISSUE) == "conflicting_specs"


@pytest.mark.parametrize("more", [
    {"merged": False}, {"merged": False, "state": "closed"}, {"head_repo_id": 2002}, {"base": "release"},
    {"head": "feature/returns"}, {"head": "fix/returns"}, {"head": "specs/returns"}, {"head": "spec"},
], ids=["open", "closed", "fork", "other base", "feature", "fix", "specs", "spec"])
def test_any_other_pull_request_is_ignored_whatever_it_changed(hub, github, more):
    by_pull_request(github, RETURNS, files=[f"{SPEC_DIR}/spec.md", f"{RETURNS}/spec.md", "specs/third/x.md"], **more)
    assert resolved(hub, BY_ISSUE).spec.spec_dir == SPEC_DIR
    assert "/pulls/60/files" not in github.reads()
    unnamed(github)
    assert unresolved(hub, BY_ISSUE) == "no_spec_reference"


@pytest.mark.parametrize("text", [
    None, "", "- a\n- list\n", "just words", "metadata: [1, 2]\n", "metadata: {annotations: words}\n",
    "{ not: [yaml", "a: 1\n---\nb: 2\n", "when: 2026-99-99\n", "[" * 3000, CATALOG.format("another/annotation: '7'"),
    CATALOG.format("serverlessops.io/spec-issue:"), CATALOG.format("serverlessops.io/spec-issue: TBD"),
    CATALOG.format("serverlessops.io/spec-issue: '0'"), CATALOG.format("serverlessops.io/spec-issue: true"),
    CATALOG.format("serverlessops.io/spec-issue: ['7']"), CATALOG.format("serverlessops.io/spec-issue: '7 and 12'"),
], ids=range(17))
def test_a_catalog_file_that_says_nothing_or_makes_no_sense_names_no_issue_and_stops_nobody(hub, github, text):
    github.push("main", {"specs/returns/spec.md": "# Returns\n", "specs/returns/catalog-info.yaml": text})
    assert resolved(hub, BY_ISSUE).spec.spec_dir == SPEC_DIR
    unnamed(github)
    github.push("main", {f"{SPEC_DIR}/catalog-info.yaml": text})
    assert unresolved(hub, BY_ISSUE) == "no_spec_reference"


@pytest.mark.parametrize("value", ["7", "'7'", "'#7'", "' 7 '"])
def test_an_issue_may_be_written_in_a_catalog_file_as_a_number_or_as_text(hub, github, value):
    unnamed(github)
    github.push("main", {f"{SPEC_DIR}/catalog-info.yaml": CATALOG.format(f"serverlessops.io/spec-issue: {value}")})
    assert resolved(hub, BY_ISSUE).spec.spec_dir == SPEC_DIR


@pytest.mark.parametrize("failing", [f"/contents/{RETURNS}/catalog-info.yaml", "/pulls/60/files",
                                     f"GET /repos/{SLUG}/pulls/60?", f"/issues/{ISSUE}/timeline"])
@pytest.mark.parametrize("status, reason", [(503, "unavailable"), (403, "denied")])
def test_a_source_that_could_not_be_read_stops_the_request(workflow, requester, github, tick, failing, status, reason):
    github.push("main", {f"{RETURNS}/spec.md": "# Returns\n"})
    by_pull_request(github)
    failing = failing.rstrip("?")
    github.fail(on=failing, status=status, times=50)
    outcome = work_on(workflow, requester)
    assert outcome.code == "unresolved" and outcome.detail["reason"] == reason
    tick()
    assert the_run(workflow) is None and github.writes() == []


def test_with_no_source_the_answer_names_the_four_ways(workflow, requester, github):
    unnamed(github)
    outcome = work_on(workflow, requester)
    assert outcome.code == "unresolved" and outcome.detail["reason"] == "no_spec_reference"
    for way in ("Spec: specs/", f"Related Issue: #{ISSUE}", "serverlessops.io/spec-issue", "`spec/` or `plan/`"):
        assert way in outcome.text


def test_a_pull_request_to_a_spec_that_is_not_on_main_is_not_a_spec(hub, github):
    unnamed(github)
    by_pull_request(github, "specs/gone")
    assert unresolved(hub, BY_ISSUE) == "spec_not_found"


def test_what_it_costs_is_one_read_for_each_spec_and_one_for_the_files_of_each_pull_request(
        workflow, requester, github):
    github.push("main", {f"specs/s{n}/spec.md": "# Another\n" for n in range(4)})
    by_pull_request(github)
    assert work_on(workflow, requester).code == "queued"
    reads = github.reads()
    assert len([read for read in reads if read.endswith("/catalog-info.yaml")]) == 5
    assert sorted(read for read in reads if "/pulls/" in read) == [
        f"/pulls/{PLAN_PULL}", f"/pulls/{PLAN_PULL}/files", "/pulls/60", "/pulls/60/files"]  # none of them twice


# --- the two Plan checks ------------------------------------------------------


def break_merge(github):
    github.pulls[PLAN_PULL].update(merged=False, state="open")


def break_tasks(github):
    github.push("main", {f"{SPEC_DIR}/tasks.md": None}, message="no tasks")


@pytest.mark.parametrize("merge_passes", [True, False])
@pytest.mark.parametrize("tasks_pass", [True, False])
def test_only_both_checks_passing_starts(workflow, requester, github, tick, merge_passes, tasks_pass):
    if not merge_passes:
        break_merge(github)
    if not tasks_pass:
        break_tasks(github)
    outcome = work_on(workflow, requester)
    tick()
    if merge_passes and tasks_pass:
        assert outcome.code == "queued" and the_run(workflow).state == IMPLEMENTING
        return
    assert outcome.code == "plan_unverified" and the_run(workflow) is None
    expected = ([] if merge_passes else [{"check": "merged_plan_pull", "result": "fail", "reason": "not_merged"}]) + \
               ([] if tasks_pass else [{"check": "tasks_on_main", "result": "fail", "reason": "tasks_missing"}])
    assert outcome.detail["plan"] == expected  # each failed check, with its own reason
    assert ("is not merged" in outcome.text) == (not merge_passes)
    assert ("tasks.md` is not on `main`" in outcome.text) == (not tasks_pass)
    assert github.writes() == [] and workflow.runner.launched == []


def test_each_check_is_made_even_when_the_other_fails(hub, github, clock):
    break_merge(github)
    break_tasks(github)
    found = evidences.probe(hub, resolved(hub, BY_SPEC), clock())
    assert (found["merge_result"], found["tasks_result"]) == ("fail", "fail")
    assert found["reason_codes"] == {"merge": "not_merged", "tasks": "tasks_missing"}
    assert not evidences.verified(found)


def test_a_passing_plan_records_what_proved_it(hub, github, clock):
    found = evidences.probe(hub, resolved(hub, BY_ISSUE), clock())
    assert evidences.verified(found)
    assert (found["merge_result"], found["tasks_result"]) == ("pass", "pass")
    assert found["pr_id"] == 7000 + PLAN_PULL and found["head_ref"] == f"plan/{SPEC}"
    assert found["merge_metadata"] == {"number": PLAN_PULL, "merged_at": "2026-12-01T00:00:00Z",
                                       "merge_commit_sha": None}
    assert found["main_sha"] == github.branches["main"] and found["tasks_path"] == f"{SPEC_DIR}/tasks.md"
    assert found["observed_at"] == clock() and found["planned_task_ids"] == ["T001", "T002", "T003"]
    assert found["reason_codes"] == {"merge": None, "tasks": None}


def test_a_plan_pull_request_that_could_not_be_read_stops_before_the_check(workflow, requester, github, tick):
    # It is also where the spec is looked for, so nothing is established without it (spec 008, FR-012).
    github.fail(on=f"GET /repos/{SLUG}/pulls/{PLAN_PULL}", status=503, times=50)
    outcome = work_on(workflow, requester)
    assert outcome.code == "unresolved" and outcome.detail == {"reason": "unavailable"}
    assert "could not be read just now" in outcome.text and "Plan" not in outcome.text
    tick()
    assert the_run(workflow) is None and github.writes() == [] and workflow.runner.launched == []


def test_a_check_that_could_not_be_read_is_unavailable_not_failed_and_not_passed(workflow, requester, github, tick):
    github.fail(on=f"/contents/{SPEC_DIR}/tasks.md", status=503, times=50)
    outcome = work_on(workflow, requester)
    assert outcome.code == "plan_unverified"
    assert outcome.detail["plan"] == [{"check": "tasks_on_main", "result": "unavailable", "reason": "unreadable"}]
    assert "could not be read" in outcome.text
    tick()
    assert github.writes() == [] and workflow.runner.launched == []


@pytest.mark.parametrize("change, reason", [
    (lambda hub: hub.pulls[PLAN_PULL].update(merged=False, state="closed"), "not_merged"),
    (lambda hub: hub.pulls[PLAN_PULL].update(head="plan/another-spec"), "wrong_head"),
    (lambda hub: hub.pulls[PLAN_PULL].update(head=f"feature/{SPEC}"), "wrong_head"),
    (lambda hub: hub.pulls[PLAN_PULL].update(head_repo_id=2002), "wrong_repository"),
    (lambda hub: hub.pulls[PLAN_PULL].update(base="release"), "wrong_base"),
    (lambda hub: hub.issues[ISSUE].update(body=f"Spec: {SPEC_DIR}\nPlan: https://github.com/{SLUG}/pull/404"),
     "no_linked_pull"),
    (lambda hub: hub.issues[ISSUE].update(
        body=f"Spec: {SPEC_DIR}\nPlan: https://github.com/AnotherOrg/shop/pull/{PLAN_PULL}"), "no_linked_pull"),
])
def test_a_linked_pull_request_is_checked_and_not_taken_at_its_word(hub, github, clock, change, reason):
    change(github)
    found = evidences.probe(hub, resolved(hub, BY_SPEC), clock())
    assert (found["merge_result"], found["reason_codes"]["merge"]) == ("fail", reason)
    assert found["tasks_result"] == "pass" and found["pr_id"] is None


def test_a_merged_pull_request_from_a_like_named_branch_alone_proves_nothing(hub, github, clock):
    # A branch called plan/<spec> exists and was merged, but the issue does not link it.
    github.issues[ISSUE]["body"] = f"Spec: {SPEC_DIR}"
    found = evidences.probe(hub, resolved(hub, BY_SPEC), clock())
    assert found["merge_result"] == "fail" and found["reason_codes"]["merge"] == "no_linked_pull"


def test_github_s_own_record_of_the_link_counts_without_a_link_in_the_text(hub, github, clock):
    github.issues[ISSUE]["body"] = f"Spec: {SPEC_DIR}"
    github.link(ISSUE, PLAN_PULL)
    assert evidences.verified(evidences.probe(hub, resolved(hub, BY_SPEC), clock()))


def test_tasks_that_exist_only_off_main_do_not_count(hub, github, clock):
    break_tasks(github)
    github.push(f"plan/{SPEC}", {f"{SPEC_DIR}/tasks.md": "- [ ] T001 a task\n"})
    found = evidences.probe(hub, resolved(hub, BY_SPEC), clock())
    assert (found["tasks_result"], found["reason_codes"]["tasks"]) == ("fail", "tasks_missing")
    assert found["planned_task_ids"] == []


def test_tasks_are_read_at_the_commit_that_was_pinned(hub, github, clock):
    target = resolved(hub, BY_SPEC)
    break_tasks(github)  # main moves on after the target was resolved
    found = evidences.probe(hub, target, clock())
    assert found["tasks_result"] == "pass" and found["main_sha"] == target.spec.main_sha != github.branches["main"]


# --- the boundary with the runner ---------------------------------------------


def started(workflow, requester, tick):
    assert work_on(workflow, requester).code == "queued"
    tick()
    return the_run(workflow)


def test_without_the_command_in_the_pinned_checkout_nothing_is_begun(workflow, requester, github, tick, notices):
    github.push("main", {SKILL_PATH: None, ".claude/skills/specify-implement/SKILL.md": "---\nname: specify-implement\n---\n"})
    work_on(workflow, requester)
    tick()
    run = the_run(workflow)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("skill", "missing_command")
    assert github.writes() == [] and workflow.runner.launched == []  # a like-named skill is not a substitute
    assert notices.codes() == ["blocked"]


def test_the_runner_is_given_the_pinned_checkout_and_no_credential(workflow, requester, github, tick):
    run = started(workflow, requester, tick)
    job = workflow.runner.job()
    assert job["checkout_sha"] == run.main_sha and job["expected_parent"] == run.main_sha
    assert (job["run_id"], job["generation"], job["spec_dir"]) == (run.run_id, run.generation, SPEC_DIR)
    assert job["planned_task_ids"] == ["T001", "T002", "T003"]
    assert workflow.runner.archives[-1][:2] == b"\x1f\x8b"  # the checkout came with it, as an archive
    shown = repr(job) + repr(workflow.runner.launched)
    for never in ("ghs_", "PRIVATE KEY", "arn:secret"):
        assert never not in shown


def test_where_an_attempt_cannot_be_kept_apart_nothing_is_begun_and_nothing_else_is_tried(
        workflow, requester, github, tick, notices):
    workflow.runner.cannot = "no_namespaces"
    run = started(workflow, requester, tick)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("isolation", "no_namespaces")
    assert github.writes() == [] and workflow.runner.launched == []  # no branch, no comment, no other way
    assert notices.codes() == ["blocked"] and notices.sent[0][2]["confirmed"] == []


def test_a_deployment_that_can_make_no_attempt_says_so_and_writes_nothing(workflow, requester, github, tick):
    workflow.executor = None
    run = started(workflow, requester, tick)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("launch", "attempt_unavailable")
    assert github.writes() == []


def test_a_run_that_finds_another_attempt_under_way_keeps_its_turn(workflow, requester, github, tick):
    workflow.runner.busy = True
    work_on(workflow, requester)
    before = the_run(workflow)
    assert tick()["waiting"] == 1
    run = the_run(workflow)
    assert run.state == QUEUED and run.due_at == before.due_at and run.backoff == 0  # it is not put off
    assert github.writes() == [] and workflow.runner.launched == []
    workflow.runner.busy = False
    assert tick()["advanced"] == 1 and len(workflow.runner.launched) == 1


def test_a_job_that_was_accepted_and_never_started_the_command_is_not_a_start(workflow, requester, tick, notices, clock):
    run = started(workflow, requester, tick)
    assert run.state == IMPLEMENTING and run.invocations == [] and notices.codes() == ["started"]
    clock.advance(jobs.JOB_SECONDS + 1)
    tick()
    run = the_run(workflow)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("invoke", "time_limit")
    assert run.invocations == [] and notices.codes() == ["started", "blocked"]
    assert notices.sent[1][2]["confirmed"] == ["branch", "start_comment"]


def test_work_reported_without_starting_the_command_is_refused(workflow, requester, tick):
    started(workflow, requester, tick)
    workflow.runner.will(checkpoint(["T001"], {"src/cart.py": "TOTAL = 1\n"}))
    assert workflow.runner.step() == {"error": "not_invoked"}
    assert the_run(workflow).state == IMPLEMENTING and the_run(workflow).commits == []


def test_the_command_s_own_refusal_is_reported_as_its_blocker(workflow, requester, github, tick, notices):
    work_on(workflow, requester)
    tick()
    workflow.runner.invoke()
    workflow.runner.will(blocked("prerequisites", "tasks_missing"))
    assert taken(workflow.runner.step())
    run = the_run(workflow)
    assert run.state == BLOCKED and run.blocker["step"] == "prerequisites" and run.blocker["reason"] == "tasks_missing"
    assert run.blocker["source"] == "skill"
    assert notices.codes() == ["started", "blocked"]
    assert github.open_pulls() == []


def test_a_result_from_a_job_that_was_replaced_changes_nothing(workflow, requester, github, tick):
    started(workflow, requester, tick)
    old = workflow.runner.launched[-1]
    workflow.runner.invoke()
    workflow.runner.will(blocked("validate", "tests_failed"))
    workflow.runner.step()
    work_on(workflow, requester)
    go_on(workflow, requester)
    tick()
    assert the_run(workflow).state == IMPLEMENTING and len(workflow.runner.launched) == 2
    before = the_run(workflow).version
    workflow.runner.will(blocked("validate", "still_failing", job_id=old))
    assert workflow.runner.step() == {"error": "wrong_job"}
    assert the_run(workflow).state == IMPLEMENTING and the_run(workflow).version == before


def test_a_runner_s_second_report_of_a_blocker_is_not_a_second_notice(workflow, requester, tick, notices):
    started(workflow, requester, tick)
    workflow.runner.invoke()
    workflow.runner.will(blocked("validate", "tests_failed"), blocked("validate", "tests_failed"))
    assert taken(workflow.runner.step())
    assert workflow.runner.step() == {"error": "finished"}
    assert notices.codes() == ["started", "blocked"]


# --- a repository of another owner (spec 007) ---------------------------------


@pytest.fixture
def theirs(clock, github, app, monkeypatch):
    """A repository that has the same name, number and spec as the first, and another owner."""
    hub = planned(FakeGitHub(clock, org="Acme", repo_id=2002, installation=5151))
    monkeypatch.setattr(app, "send", Owners(github, hub).send)
    yield hub
    hub.check_rules()


def test_another_owner_s_repository_is_worked_on_from_the_request_to_its_one_pull_request(
        workflow, requester, github, theirs, tick, look):
    workflow.runner.github = theirs
    outcome = work_on(workflow, requester, slug="acme/Shop")
    assert outcome.code == "queued" and outcome.detail["spec"] == f"Acme/shop:{SPEC_DIR}"
    tick()
    run = workflow.store.load(2002, SPEC_DIR)
    assert run.state == IMPLEMENTING and run.repository == "Acme/shop"  # as GitHub calls it
    workflow.runner.invoke()
    assert taken(send(workflow.runner, first_group(), second_group(), complete())[-1])
    for _ in range(3):
        look()
    run = workflow.store.load(2002, SPEC_DIR)
    assert run.state == READY and run.pr["url"].startswith("https://github.com/Acme/shop/pull/")
    [pull] = theirs.open_pulls()
    assert pull["user"] == BOT and not pull["merged"]
    # Nothing of the first repository was so much as read, and no token was given for it.
    assert github.calls == [] and the_run(workflow) is None
    assert all(asked["repositories"][0].lower() == "shop" for asked in theirs.token_requests)


def test_a_name_that_is_now_another_repository_s_is_not_worked_in(workflow, requester, github, tick, notices):
    work_on(workflow, requester)
    github.repo_id = 3003  # the one that was asked about is gone, and another has its name
    before = github.writes()
    tick()
    workflow.runner.github.repo_id = 1001
    run = the_run(workflow)
    assert run.state == BLOCKED and (run.blocker["step"], run.blocker["reason"]) == ("repository", "another_repository")
    assert github.writes() == before == [] and workflow.runner.launched == [] and notices.codes() == ["blocked"]


@pytest.mark.parametrize("when", ["result", "attempt gone", "checks"])
def test_later_steps_ask_too_whether_it_is_still_that_repository(workflow, requester, github, tick, look, when):
    started(workflow, requester, tick)
    workflow.runner.invoke()
    if when == "checks":
        assert taken(send(workflow.runner, first_group(), second_group(), complete())[-1])
    before = github.writes()
    github.repo_id = 3003
    monkey, workflow.runner.github = workflow.runner.github, SimpleNamespace(repo_id=1001, commits=github.commits)
    if when == "result":
        assert send(workflow.runner, first_group())[0]["blocker"]["reason"] == "another_repository"
    elif when == "attempt gone":
        workflow.runner.dead = True
        look(700)
    else:
        look()
    workflow.runner.github = monkey
    assert the_run(workflow).blocker["reason"] == "another_repository" and github.writes() == before


# --- whose question it is (spec 007) ------------------------------------------


def test_another_member_s_request_leaves_a_question_with_the_one_who_was_asked(
        workflow, requester, other_requester, github, tick, notices):
    started(workflow, requester, tick)
    stop_work(workflow, tick)
    assert work_on(workflow, requester).code == "awaiting_consent"
    before, writes = the_run(workflow), github.writes()
    outcome = work_on(workflow, other_requester)
    assert outcome.code == "awaiting_requester" and "?" not in outcome.text
    assert vars(the_run(workflow)) == vars(before)  # who asked, where, for what, and what they were shown
    assert go_on(workflow, other_requester).code == "not_outstanding"
    tick()
    assert github.writes() == writes and len(workflow.runner.launched) == 1
    assert go_on(workflow, requester).code == "queued"
    tick()
    assert len(workflow.runner.launched) == 2
    assert all(context == requester.reply_context for context, _, _ in notices.sent)


def test_once_there_is_no_question_left_another_member_may_ask_for_the_work(
        workflow, requester, other_requester, github, tick):
    started(workflow, requester, tick)
    stop_work(workflow, tick)
    work_on(workflow, requester)
    del github.branches[BRANCH]  # a person removed what there was, so there is nothing to go on with
    assert work_on(workflow, other_requester).code == "queued"
    run = the_run(workflow)
    assert run.generation == 2 and run.requester_principal == other_requester.principal  # it is a run of their own
    assert go_on(workflow, requester).code == "not_outstanding"


def stop_work(workflow, tick):
    workflow.runner.invoke()
    workflow.runner.will(blocked("validate", "tests_failed"))
    assert taken(workflow.runner.step())


@pytest.mark.parametrize("again, kept", [("the same person", 101), ("someone else", None)])
def test_a_github_id_verified_earlier_stays_with_that_person_and_that_run(
        workflow, requester, other_requester, github, tick, again, kept):
    started(workflow, requester, tick)
    run = the_run(workflow)
    run.requester_github_user_id = 101  # as an earlier version recorded it
    workflow.store.save(run)
    stop_work(workflow, tick)
    asks = requester if again == "the same person" else other_requester
    assert work_on(workflow, asks).code == "awaiting_consent"
    assert go_on(workflow, asks).code == "queued"
    run = the_run(workflow)
    assert (run.generation, run.requester_principal, run.requester_github_user_id) == (1, asks.principal, kept)


def test_a_github_id_verified_earlier_is_not_carried_into_a_new_generation(workflow, requester, github, tick):
    workflow.runner.cannot = "no_namespaces"
    started(workflow, requester, tick)
    run = the_run(workflow)
    run.requester_github_user_id = 101
    workflow.store.save(run)
    assert work_on(workflow, requester).code == "queued"
    assert (the_run(workflow).generation, the_run(workflow).requester_github_user_id) == (2, None)
