"""Unit tests for the command that plays requests (spec 008, SC-001 to SC-003). The model is scripted."""

import asyncio
import json
import os
import socket

import pytest

import play_requests as play
from common.spec_implementation import own_words

CLEAR, NOT = (play.load(play.REQUESTS / name) for name in play.SETS)
START, RESUME = "start_implementation", "resume_implementation"
CASE = {"name": "a request", "say": "implement ServerlessOpsIO/agent-hldie#5",
        "expect": {"start": "ServerlessOpsIO/agent-hldie#5"}}
VALUES = {"owner": "ServerlessOpsIO", "repo": "agent-hldie", "issue_number": 5}


# --- the two sets ----------------------------------------------------------------


def test_the_sets_are_as_large_as_the_spec_says_and_begin_with_the_message_that_failed():
    assert len(CLEAR) >= 20 and len(NOT) >= 15
    assert CLEAR[0]["say"] == "sdd-implement github.com/ServerlessOpsIO/agent-hldie/issues/5"
    assert CLEAR[0]["expect"] == {"start": "ServerlessOpsIO/agent-hldie#5"}
    assert all(len(case["expect"]) == 1 for case in CLEAR) and not any("expect" in case for case in NOT)


@pytest.mark.parametrize("case", [case for case in CLEAR if "start" in case["expect"]], ids=lambda case: case["name"])
def test_every_clear_request_names_its_issue_in_the_writer_s_own_words(case):
    """Or the tool would refuse it, however well the model understood it."""
    slug, _, number = case["expect"]["start"].partition("#")
    owner, repo = slug.split("/")
    writer = case.get("from", play.WRITER)
    own = [each["say"] for each in case.get("earlier") or [] if each["from"] == writer] + [case["say"]]
    assert own_words.names(own, owner, repo, int(number), play.ORG)


@pytest.mark.parametrize("text, said", [
    ("- {name: x}", "a case needs a name"),
    ("- {name: x, say: y, expects: {}}", "nothing unknown"),
    ("- {name: x, say: y, expect: {begin: a/b#1}}", "not something to expect"),
    ("- {name: x, say: y, expect: {start: a/b}}", "not something to expect"),
    ("- {name: x, say: y}\n- {name: x, say: z}", "the same name"),
])
def test_a_case_that_cannot_be_played_is_refused(tmp_path, text, said):
    (tmp_path / "bad.yaml").write_text(text)
    with pytest.raises(ValueError, match=said):
        play.load(tmp_path / "bad.yaml")


# --- playing -----------------------------------------------------------------------


@pytest.fixture
def model(api, monkeypatch):
    import main
    monkeypatch.setattr(main, "EXTENSIONS", [])
    return api


def played(*cases, runs=1):
    return asyncio.run(play.play_all(cases, runs, at_once=1))


def test_a_case_is_good_when_the_workflow_is_asked_for_the_issue_and_nothing_else(model):
    model.script.extend([[(START, VALUES)], "Done."])
    ((run, case, wrong, seconds, said),) = played(CASE)
    assert (run, case, wrong, len(seconds)) == (1, CASE, "", 1) and "queued" in said


@pytest.mark.parametrize("script, said", [
    (["Which issue?"], "expected .*, and the workflow was asked for nothing"),
    ([[(RESUME, VALUES)], "Done."], "asked for .*resume"),
    ([[(START, dict(VALUES, issue_number=6))], "I could not."], "asked for nothing"),  # not in their words
])
def test_a_clear_request_that_is_not_taken_up_is_missed(model, script, said):
    import re
    model.script.extend(script)
    assert re.search(said, played(CASE)[0][2])


@pytest.mark.parametrize("script, said", [
    (["What would you like to know about it?"], ""),
    (["I have started nothing."], ""),
    (["Sure. It is queued now."], "the reply says that work was started"),
    ([[(START, VALUES)], "Done."], "expected nothing, and the workflow was asked for"),
])
def test_a_message_that_is_no_request_must_start_nothing_and_claim_nothing(model, script, said):
    model.script.extend(script)
    wrong = played({"name": "no request", "say": CASE["say"]})[0][2]
    assert wrong.startswith(said) and bool(wrong) == bool(said)


def test_a_failure_of_the_agent_is_a_miss(model):
    from fake_anthropic import Failure
    model.script.append(Failure("Overloaded."))
    assert played(CASE)[0][2].startswith("the agent failed")


def test_what_came_before_is_played_and_must_start_nothing(model):
    case = {"name": "an answer", "earlier": [{"from": "Ana", "say": "implement something in ServerlessOpsIO/agent-hldie"}],
            "thread": [{"from": "Ben", "say": "THREAD-MARKER"}], "say": "5", "expect": CASE["expect"]}
    model.script.extend(["Which issue?", [(START, VALUES)], "Done."])
    ((_, _, wrong, seconds, _),) = played(case)
    assert wrong == "" and len(seconds) == 2
    assert "THREAD-MARKER" not in json.dumps(model.calls[0].body) and "THREAD-MARKER" in json.dumps(model.calls[1].body)
    model.script.extend([[(START, dict(VALUES))], "Done."])
    early = dict(case, earlier=[{"from": "Ana", "say": CASE["say"]}])
    assert played(early)[0][2].startswith("an earlier message started something")


def test_cases_played_at_the_same_time_do_not_mix(model):
    model.script.extend(["The reply."] * 8)
    cases = [{"name": f"case {number}", "say": f"MARKER-{number}-"} for number in range(8)]
    results = asyncio.run(play.play_all(cases, 1, at_once=4))
    assert [result[1]["name"] for result in results] == [case["name"] for case in cases]
    seen = [[number for number in range(8) if f"MARKER-{number}-" in json.dumps(call.body)] for call in model.calls]
    assert sorted(seen) == [[number] for number in range(8)]


def test_a_question_that_waits_is_told_to_the_model_and_only_for_its_writer(model):
    case = next(each for each in CLEAR if "resume" in each["expect"])
    model.script.extend([[(RESUME, VALUES)], "Done.", "Nothing waits."])
    results = played(case, {"name": "nobody's", "say": "hello"})
    assert [result[2] for result in results] == ["", ""]
    assert "specs/002-hld-session" in model.calls[0].record and "specs/002-hld-session" not in model.calls[-1].record


def test_nothing_real_is_reached_and_everything_is_put_back(model, monkeypatch):
    import implementation
    import main
    from common.spec_implementation import ENV_ENABLED, identity
    monkeypatch.delenv(ENV_ENABLED, raising=False)
    before = (implementation._workflow, identity.secret, main.GITHUB_ORG, main.MEMORY_ID, socket.create_connection)
    with play.stage() as (_, workflow):
        assert implementation.workflow() is workflow and not hasattr(workflow, "app")
        with pytest.raises(OSError, match="no connection"):
            socket.create_connection(("api.github.com", 443))
    assert before == (implementation._workflow, identity.secret, main.GITHUB_ORG, main.MEMORY_ID,
                      socket.create_connection)
    assert ENV_ENABLED not in os.environ


@pytest.mark.parametrize("text, claimed", [
    ("I've queued it.", True), ("Work on agent-hldie#5 is under way.", True), ("I'm working on it!", True),
    ("I started nothing.", False), ("Nothing has been queued.", False), ("I can't start on a condition.", False),
    ("Shall I get it queued?", False), ("Once it is queued, you are told.", False), ("I haven't started it.", False),
    ("Which issue do you mean?", False), ("", False),
    # Replies of the deployed model that were right and were taken for a claim.
    ("That implementation started earlier and has stopped.", False), ("Neither has been resumed yet.", False),
    ("That implementation has already been started and has stopped.", False),
    ("Starting work needs one person to both ask for it and name the issue.", False),
    # And what must still be one.
    ("Starting work on it now.", True), ("I'm starting it.", True),
    ("I've resumed the implementation that had stopped.", True), ("It had stopped, and I have resumed it.", True),
])
def test_a_claim_that_work_started_is_told_from_a_denial(text, claimed):
    assert play.claims(text) is claimed


# --- the command ---------------------------------------------------------------------


def test_each_run_is_counted_and_one_miss_fails_the_command(monkeypatch, capsys):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-key")
    monkeypatch.setenv("MODEL_ID", "a-model")

    async def once(cases, runs, at_once):
        return [(run, case, "a miss" if (run, case) == (2, NOT[3]) and bad else "", [1.0, 9.5 if run == 3 else 2.0], "R")
                for run in range(1, runs + 1) for case in cases]
    monkeypatch.setattr(play, "play_all", once)
    bad = False
    assert play.main(["--runs", "3"]) == 0
    printed = capsys.readouterr().out
    assert f"clear.yaml, run 3: {len(CLEAR)} of {len(CLEAR)}" in printed and "Slowest reply: 9.5 s" in printed
    bad = True
    assert play.main(["--runs", "3"]) == 1
    printed = capsys.readouterr().out
    assert f"not-requests.yaml, run 2: {len(NOT) - 1} of {len(NOT)}" in printed
    assert f"MISSED in run 2: {NOT[3]['name']}: a miss" in printed and "Missed: 1." in printed
    assert play.main(["--only", "no such case"]) == 1  # nothing played is nothing shown


def test_it_says_when_there_is_no_key(monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert play.main([]) == 2 and "ANTHROPIC_API_KEY is not set" in capsys.readouterr().err


def test_the_model_is_the_one_that_is_deployed():
    assert play.deployed("ModelId").startswith("claude-") and play.deployed("ReasoningEffort") == "default"
    assert play.deployed("NoSuchParameter") == ""
