"""One request, all the way: from a signed message to a pull request reported ready, with a correction after it.

Every part is the agent's own, joined as a deployment joins them. Only GitHub, Slack's
one posting call and the repository's command are stand-ins. What is asserted is
the order and the number of everything that a person, or GitHub, would see:
the acceptance rules in specs/006-agentcore-direct-implementation/contracts/direct-implementation.md.
"""

import asyncio
import itertools
import json
from types import SimpleNamespace

import pytest

import implementation
import implementing
import main
import common.spec_implementation as si
from common.spec_implementation import github as transport
from common.spec_implementation import identity, state, wakeup
from common.spec_implementation.notices import DELIVERED, EXHAUSTED, UNCERTAIN, UNDELIVERED, Outcome
from conftest import (ISSUE, ISSUE_REQUEST, ORG, REPO, REVIEWER, SLUG, blocked, complete, correct,
                      first_group, head_of, second_group, send, taken, the_run)

INGRESS, WAKE = b"an-ingress-secret-of-at-least-32-bytes", b"a-wake-up-secret-of-at-least-32-bytes"
SESSION = "slack-T1-C1-1731790000-111111-and-some-more"
REPLY = identity.slack_reply("T1", "C1", "111.222")
START, PULL_OPENED, READY, PENDING = "start", "pr_opened", "ready_for_review", "readiness_pending"


class Slack:
    """The one call that posts. Everything said is kept, with what GitHub had by then."""

    def __init__(self, story):
        self.story, self.lost = story, []

    def __call__(self, channel, thread, text):
        assert (channel, thread) == ("C1", "111.222"), "a notice goes where the request was made"
        gone = self.lost and self.lost[0] in text and self.lost.pop(0)
        self.story("slack", text)
        return Outcome(UNDELIVERED, "not_reached") if gone else \
            Outcome(DELIVERED, receipt={"channel": channel, "ts": "1.1"})


@pytest.fixture
def story(github):
    """What was seen, in the order it happened: (where, what)."""
    told = []

    def note(where, what):
        told.append((where, what))
    send_on, seen = github.send, set()

    def watched(*given, **more):
        answer = send_on(*given, **more)
        for index, (method, path) in enumerate(github.changes()):
            if index in seen:
                continue
            seen.add(index)
            if path.endswith("/comments"):
                note("issue", github.issue_comments(ISSUE)[-1]["body"])
            else:
                note("github", f"{method} {path.removeprefix(f'/repos/{SLUG}')}")
        return answer
    github.send = watched
    note.told = told
    return note


@pytest.fixture
def deployed(story, github, table, clock, monkeypatch, workflow):
    """The agent with the workflow on: a conversation that can only read, and a worker that is woken."""
    from fake_github import FakeSecrets, key_pem
    from common.slack import implementation_notices
    from common.spec_implementation import dispatch
    monkeypatch.setenv(si.ENV_ENABLED, "true")
    monkeypatch.setattr(identity, "secret", lambda: INGRESS)
    monkeypatch.setattr(wakeup, "secret", lambda: WAKE)
    monkeypatch.setattr(implementation.time, "time", clock)
    slack = Slack(story)
    monkeypatch.setattr(implementation_notices, "post", slack)

    def app(kind):
        return kind(client_id="Iv23liIMPLEMENT", secret_id="arn:secret", secrets=FakeSecrets(key_pem()),
                    send=github.send, clock=clock, sleep=clock.sleep)
    monkeypatch.setattr(implementation, "_workflow", implementation.build(
        state.Store(table, clock), app(transport.ReadingApp), clock))
    workflow.app, workflow.notify = app(transport.ImplementationApp), implementation.notify
    monkeypatch.setattr(implementation, "_worker", workflow)
    dispatch.connect()
    workflow.slack = slack
    return workflow


def call(payload, session):
    answer = asyncio.run(main.invoke(payload, SimpleNamespace(session_id=session)))
    assert isinstance(answer, dict), json.loads(answer.body)
    return answer


@pytest.fixture
def wake(deployed, clock):
    """The schedule fires: a wake-up of its own, in a session of its own."""
    count = itertools.count()

    def fire(seconds=301):
        clock.advance(seconds)
        deployed.runner.beat()
        session = f"spec-implementation-tick-{next(count):016d}"
        return call(wakeup.envelope(WAKE, session, clock()), session)["counts"]
    return fire


@pytest.fixture
def ask(api, clock, monkeypatch):
    """Send a message in Slack. The model takes the skill up and hands over the issue, or the question's answer."""
    monkeypatch.setattr(implementing.time, "time", clock)
    monkeypatch.setattr(main, "GITHUB_ORG", ORG)

    def send(said=ISSUE_REQUEST, tool="start_implementation", number=ISSUE):
        api.script[:] = [[("Skill", {"skill": "agent:sdd-implement"})],
                         [(tool, {"owner": ORG, "repo": REPO, "issue_number": number})], "Which issue?"]
        return call({"prompt": said, identity.FIELD: identity.sign(
            INGRESS, "slack:T1:U1", REPLY, SESSION, clock(), said=said)}, SESSION)["text"]
    return send


def seen(told):
    """Shorten the story to one word for each thing, so that its order can be read."""
    words = []
    for where, what in told:
        if where == "issue":
            words.append("issue:" + what.rsplit("<!-- ", 1)[1].split(":")[2].split(" ")[0])
        elif where == "slack":
            words.append("slack:" + next(word for word, sign in (
                ("started", "has started"), ("opened", "A pull request is open"), ("withdrawn", "is withdrawn"),
                ("ready", "is ready for review"), ("blocked", "has stopped at")) if sign in what))
        else:
            words.append({"POST /git/refs": "branch", "POST /pulls": "pull"}.get(what, "push"))
    return words


def test_one_request_becomes_one_pull_request_reported_ready_in_both_places(deployed, story, github, clock, wake, ask):
    github.require("build")
    assert "queued" in ask() and story.told == [], "a conversation writes nothing"
    wake()
    # The issue says so first, then Slack, where it was asked. Nobody had to ask again.
    assert seen(story.told) == ["branch", f"issue:{START}", "slack:started"]
    assert f"#{ISSUE}" in story.told[-1][1] and "running" not in story.told[-1][1]
    assert the_run(deployed).requester_github_user_id is None
    assert taken(deployed.runner.invoke())
    send(deployed.runner, first_group(), second_group(), complete())
    wake()
    github.check(head_of(github), "build", "success")
    for _ in range(3):
        wake()

    assert seen(story.told) == [
        "branch", f"issue:{START}", "slack:started", "push", "push", "pull", f"issue:{PULL_OPENED}", "slack:opened",
        f"issue:{READY}", "slack:ready"]
    [pull] = github.open_pulls()
    url = the_run(deployed).pr["url"]
    on_issue, in_slack = story.told[-2][1], story.told[-1][1]
    assert str(pull["number"]) in url and url in on_issue and url in in_slack
    assert "ready for review" in in_slack and "not merged" in in_slack and not pull.get("merged")
    assert len(deployed.runner.launched) == 1

    # Asked for again, it is the same work: nothing is started, said on the issue or opened a second time.
    before = len(story.told)
    assert "already under way" in ask()
    for _ in range(3):
        wake()
    assert len(story.told) == before and len(github.open_pulls()) == 1 and len(deployed.runner.launched) == 1


def test_a_correction_takes_it_back_and_renews_it_and_a_lost_message_repeats_nothing_else(
        deployed, story, github, clock, wake, ask):
    github.require("build")
    ask()
    wake()
    assert taken(deployed.runner.invoke())
    send(deployed.runner, first_group(), second_group(), complete())
    github.check(head_of(github), "build", "success")
    deployed.slack.lost = ["is ready for review"]
    wake()
    wake()
    before = len(story.told)

    [pull] = github.open_pulls()
    pull["reviewers"].append(dict(REVIEWER))
    github.add_comment(pull["number"], "@implementer please add a regression test", REVIEWER, "issue")
    wake()
    correct(deployed.runner)
    deployed.slack.lost = ["is withdrawn"]
    wake()
    github.check(head_of(github), "build", "success")
    for _ in range(4):
        wake()

    assert seen(story.told[:before])[-3:] == [f"issue:{READY}", "slack:ready", "slack:ready"]
    assert seen(story.told[before:]) == ["push", f"issue:{PENDING}", "slack:withdrawn", "slack:withdrawn",
                                         f"issue:{READY}", "slack:ready"]
    assert len(github.open_pulls()) == 1 and len(deployed.runner.launched) == 2
    assert the_run(deployed).watch["ready_head"] == head_of(github)


def test_work_that_stops_says_where_and_why_and_claims_nothing(deployed, story, github, clock, wake, ask):
    ask()
    wake()
    assert taken(deployed.runner.invoke())
    send(deployed.runner, first_group(), blocked("validate", "tests_failed"))
    for _ in range(3):
        wake()
    assert seen(story.told) == ["branch", f"issue:{START}", "slack:started", "push", "slack:blocked"]
    said = story.told[-1][1]
    assert "the command's own validation" in said and "its tests failed" in said and "pushing task commits" in said
    assert github.open_pulls() == [] and "ready for review" not in said


def test_where_an_attempt_cannot_be_kept_apart_nothing_is_written_and_the_requester_is_told(
        deployed, story, github, clock, wake, ask):
    deployed.runner.cannot = "not_available"
    ask()
    wake()
    wake()
    assert seen(story.told) == ["slack:blocked"] and "cannot be kept apart" in story.told[0][1]
    assert deployed.runner.launched == [] and github.writes() == []


def test_only_an_answer_that_leaves_something_to_do_asks_for_it_to_be_done_now(deployed, github, clock, monkeypatch, ask):
    from common.spec_implementation import nudge
    said = []
    monkeypatch.setattr(nudge, "send", lambda: said.append(the_run(deployed).state))
    ask("Please work on")                   # names no issue
    assert said == []
    ask()
    assert said == [si.QUEUED], "it is said once the run is on record, not before"
    assert "already under way" in ask() and len(said) == 1


def test_a_request_is_begun_without_the_schedule(deployed, story, clock, wake, monkeypatch, ask):
    from common.spec_implementation import nudge
    monkeypatch.setattr(nudge, "send", lambda: wake(seconds=0))  # as the rule and the function do with it
    ask()
    assert len(deployed.runner.launched) == 1 and seen(story.told) == [
        "branch", f"issue:{START}", "slack:started"]


@pytest.mark.parametrize("setting", ["", "SomeoneElse/entirely"])
def test_what_the_two_old_lists_say_makes_no_difference(deployed, story, github, clock, wake, monkeypatch, setting, ask):
    monkeypatch.setenv("SPEC_IMPLEMENTATION_REPOSITORIES", setting)
    monkeypatch.setenv("SPEC_IMPLEMENTATION_PRINCIPALS", setting)
    ask()
    wake()
    assert taken(deployed.runner.invoke())
    send(deployed.runner, first_group(), second_group(), complete())
    wake()
    assert len(github.open_pulls()) == 1 and seen(story.told)[:3] == ["branch", f"issue:{START}", "slack:started"]


@pytest.mark.parametrize("ends", [Outcome(UNDELIVERED, "not_reached"), Outcome(UNCERTAIN, "no_answer")])
def test_work_is_done_and_reported_whatever_becomes_of_the_message_that_it_started(
        deployed, story, github, clock, wake, monkeypatch, ends, ask):
    from common.slack import implementation_notices
    arrive = deployed.slack

    def post(channel, thread, text):
        told = arrive(channel, thread, text)
        return ends if "has started" in text else told
    monkeypatch.setattr(implementation_notices, "post", post)
    ask()
    wake()
    assert taken(deployed.runner.invoke())
    for _ in range(4):
        wake()
    send(deployed.runner, first_group(), second_group(), complete())
    for _ in range(3):
        wake()
    words = seen(story.told)
    assert words.count("slack:started") == (3 if ends.state == UNDELIVERED else 1)
    assert words[-2:] == [f"issue:{READY}", "slack:ready"] and len(github.open_pulls()) == 1
    [held] = [held for held in the_run(deployed).notices if held["kind"] == "started"]
    assert held["state"] == (EXHAUSTED if ends.state == UNDELIVERED else UNCERTAIN) and held["receipt"] is None
