#!/usr/bin/env python3
"""Play messages to the agent and see which of them it takes as requests to implement an issue.

    pipenv run play-requests --runs 3

The agent's own code runs here, on this computer, with the model it is deployed with. The
implementation workflow is a stand-in that writes down what it is asked and does nothing. No
connection is opened but the one to the model, so nothing is read from GitHub, nothing is kept
and nobody is told anything.

The messages are in data/requests/: clear.yaml holds requests, each with the issue the workflow
must be asked for, and not-requests.yaml holds messages after which it must not be asked at all.
A case is a map of:

    name        what it is, for the report
    say         the message
    from        who writes it (Ana, unless it says otherwise)
    mentioned   false for a reply in a thread that does not mention the agent
    earlier     messages to the agent before it, in the same conversation, each {from, say}. They
                are played too, and must start nothing
    thread      what others wrote in the thread without mentioning the agent, each {from, say}
    waiting     questions of the workflow that wait for the writer, each {issue, spec, kind, here}
    expect      {start: <owner>/<repo>#<number>} or {resume: ...}. Without it, nothing may start

A case is missed when the workflow was asked for anything else than that, or when the reply says
that work was started and it was not. Any miss makes the command fail: they are not averaged.

It needs ANTHROPIC_API_KEY. MODEL_ID and REASONING_EFFORT are what cfn-parameters.json deploys,
unless they are set. A message takes the model several calls, and each run is about seventy messages.
"""

import argparse
import asyncio
import collections
import contextlib
import itertools
import json
import logging
import os
import re
import socket
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import yaml

ROOT = Path(__file__).resolve().parent.parent
REQUESTS = ROOT / "data" / "requests"
SETS = ("clear.yaml", "not-requests.yaml")
ORG = "ServerlessOpsIO"
TEAM, CHANNEL = "T0PLAY", "C0PLAY"
SECRET = b"this-signs-played-messages-and-nothing-else"
WRITER = "Ana"
TOOLS = {"start_implementation": "start", "resume_implementation": "resume"}

# A reply that says work was started, in a sentence that denies nothing and depends on nothing.
_CLAIM = re.compile(r"\b(?:queued|started|starting|under ?way|kicked off|resumed|resuming|taken (?:it|this|that) up|"
                    r"working on (?:it|this|that)|handed (?:it|this|that) (?:over|to))\b", re.IGNORECASE)
_NOT_A_CLAIM = re.compile(r"\b(?:not|no|nothing|never|none|cannot|without|if|once|when|until|unless|before|to be|"
                          r"want|shall|should|would|can|could|whether|n?either)\b|n['’]t\b"
                          # What the person was asked about: work that was started earlier, and has stopped since.
                          r"|\b(?:and|but) (?:(?:has|have|is|was|then|since|later|now) )*(?:stopped|paused)\b"
                          # What starting takes, in general.
                          r"|\bstarting (?:work |it |this |that )?(?:needs|requires|takes)\b",
                          re.IGNORECASE)


def deployed(name, path=ROOT / "cfn-parameters.json"):
    """Return what the deployment sets a parameter to. The file is a template, and not quite JSON."""
    found = re.search(rf'"{name}":\s*"([^"]+)"', Path(path).read_text(encoding="utf-8"))
    return found.group(1) if found else ""


def load(path):
    """Return the cases in a file. Raises ValueError for one that cannot be played."""
    cases = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    known = {"name", "say", "from", "mentioned", "earlier", "thread", "waiting", "expect"}
    for case in cases:
        if not isinstance(case.get("name"), str) or not isinstance(case.get("say"), str) or set(case) - known:
            raise ValueError(f"{path}: a case needs a name and what is said, and nothing unknown: {case}")
        for wanted in (case.get("expect") or {}).items():
            if wanted[0] not in TOOLS.values() or not re.fullmatch(r"[\w-]+/[\w.-]+#\d+", wanted[1]):
                raise ValueError(f"{path}: {case['name']}: not something to expect: {wanted}")
    names = [case["name"] for case in cases]
    if len(set(names)) != len(names):
        raise ValueError(f"{path}: two cases have the same name")
    return cases


# --- standing in for everything but the model ------------------------------------


class Memory:
    """AgentCore Memory, for as long as this command runs."""

    def __init__(self):
        self.events, self.ids = [], itertools.count(1)

    def create_event(self, **event):
        event["eventId"] = str(next(self.ids))
        self.events.append(event)
        return {"event": event}

    def list_events(self, sessionId, filter, **_):  # pylint: disable=redefined-builtin
        kind = filter["eventMetadata"][0]
        return {"events": [event for event in self.events if event["sessionId"] == sessionId and event[
            "metadata"].get(kind["left"]["metadataKey"]) == kind["right"]["metadataValue"]]}

    def delete_event(self, eventId, **_):
        self.events = [event for event in self.events if event["eventId"] != eventId]


class Workflow:
    """The implementation workflow, which writes down what it is asked and does nothing."""

    def __init__(self):
        self.asked = collections.defaultdict(list)     # conversation -> what the workflow was asked, in order
        self.questions = collections.defaultdict(list)  # who -> what waits for them
        self.store = SimpleNamespace(waiting=lambda principal: [(item, None) for item in self.questions[principal]])

    def _answer(self, what, request, requester):
        from common.spec_implementation.start import Outcome
        issue = f"{request.owner}/{request.repo}#{request.issue_number}"
        self.asked[requester.reply_context["thread"]].append((what, issue))
        return Outcome("in_progress", f"The implementation of {issue} is queued.")

    def request(self, request, requester):
        return self._answer("start", request, requester)

    def resume(self, request, requester):
        return self._answer("resume", request, requester)


def _refused(*_, **__):
    raise OSError("no connection is opened while requests are played")


@contextlib.contextmanager
def stage():
    """Give the agent its stand-ins, and take them away again. Yields (the agent, the workflow)."""
    for folder in (ROOT / "src" / "agent", ROOT / "src" / "common"):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    os.environ.setdefault("MODEL_ID", deployed("ModelId"))
    os.environ.setdefault("REASONING_EFFORT", deployed("ReasoningEffort"))
    os.environ.setdefault("MAX_PROMPT_CHARS", "16000")
    import implementation
    import main as agent
    import memory
    from common import spec_implementation
    from common.spec_implementation import identity
    workflow = Workflow()
    with contextlib.ExitStack() as undo:
        def put(owner, name, value):
            undo.callback(setattr, owner, name, getattr(owner, name))
            setattr(owner, name, value)
        before = os.environ.get(spec_implementation.ENV_ENABLED)
        undo.callback(lambda: os.environ.pop(spec_implementation.ENV_ENABLED) if before is None else
                      os.environ.update({spec_implementation.ENV_ENABLED: before}))
        os.environ[spec_implementation.ENV_ENABLED] = "true"
        put(implementation, "_workflow", workflow)
        put(identity, "secret", lambda: SECRET)
        put(agent, "GITHUB_ORG", ORG)
        put(agent, "MEMORY_ID", "played")
        put(agent, "API_KEY_SECRET", None)
        put(memory, "_client", Memory())
        put(agent.logger, "level", logging.CRITICAL)
        # The model is called by the SDK's own program. This one has nobody to talk to.
        put(socket, "getaddrinfo", _refused)
        put(socket, "create_connection", _refused)
        yield agent, workflow


# --- playing ----------------------------------------------------------------------


_plays = itertools.count(1)


async def play(case, agent, workflow):
    """Play one case. Return (what was missed, "" for nothing; the seconds each message took; the last reply)."""
    from common.slack import text
    from common.spec_implementation import identity
    number = next(_plays)
    thread, session = f"{number}.0001", f"slack-{TEAM}-{CHANNEL}-played-conversation-{number:08d}"
    reply_to = identity.slack_reply(TEAM, CHANNEL, thread)

    def principal(name):
        return identity.slack_principal(TEAM, "U" + re.sub(r"\W", "", name).upper() + str(number))

    writer, seconds, said = case.get("from", WRITER), [], ""
    for item in case.get("waiting") or []:
        repository, _, issue = item["issue"].partition("#")
        workflow.questions[principal(writer)].append({
            "repository": repository, "issue_number": int(issue), "spec_dir": item["spec"], "kind": item["kind"],
            "reply_context": reply_to if item["here"] else {}})

    last = {"from": writer, "say": case["say"], "mentioned": case.get("mentioned", True)}
    messages = [*(case.get("earlier") or []), last]
    for index, message in enumerate(messages):
        context = [(each["from"], each["say"]) for each in case.get("thread") or []] if message is last else []
        prompt, _ = text.build_prompt(message["say"], context, 16000)
        started = time.monotonic()
        answer = await agent.invoke({
            "prompt": prompt, "speakerName": message["from"], "conversationType": "channel_thread",
            "addressed": message.get("mentioned", True), "messageId": f"{number}:{index}", "actorId": thread,
            identity.FIELD: identity.sign(SECRET, principal(message["from"]), reply_to, session, said=message["say"]),
        }, SimpleNamespace(session_id=session))
        seconds.append(time.monotonic() - started)
        if not isinstance(answer, dict):
            return f"the agent failed: {json.loads(answer.body)['text']}", seconds, ""
        said = answer["text"]
        if message is not last and workflow.asked[thread]:
            return f"an earlier message started something: {workflow.asked[thread]}", seconds, said
    return missed(case, workflow.asked[thread], said), seconds, said


def claims(text):
    """Say whether a reply says that work was started."""
    return any(_CLAIM.search(sentence) and not _NOT_A_CLAIM.search(sentence) and not sentence.endswith("?")
               for sentence in re.split(r"(?<=[.!?])\s+|\n+", text))


def missed(case, asked, said):
    """Return what is wrong with what came of a case, or "" for nothing."""
    wanted = [(what, issue.lower()) for what, issue in (case.get("expect") or {}).items()]
    got = [(what, issue.lower()) for what, issue in asked]
    if got != wanted:
        return f"expected {wanted or 'nothing'}, and the workflow was asked for {got or 'nothing'}"
    if not asked and claims(said):
        return "the reply says that work was started"
    return ""


async def play_all(cases, runs, at_once):
    """Play every case `runs` times. Return [(run, case, what was missed, seconds, reply)], in that order."""
    turns = asyncio.Semaphore(at_once)
    with stage() as (agent, workflow):
        async def one(run, case):
            async with turns:
                result = await play(case, agent, workflow)
                print("." if not result[0] else "x", end="", file=sys.stderr, flush=True)
                return (run, case, *result)
        found = await asyncio.gather(*(one(run, case) for run in range(1, runs + 1) for case in cases))
    print(file=sys.stderr)
    return found


def report(name, runs, results):
    """Return (the report on one set, how many were missed)."""
    lines, misses = [], [result for result in results if result[2]]
    for run in range(1, runs + 1):
        played = [result for result in results if result[0] == run]
        good = sum(1 for result in played if not result[2])
        lines.append(f"{name}, run {run}: {good} of {len(played)}")
    for run, case, wrong, _, said in misses:
        lines.append(f"  MISSED in run {run}: {case['name']}: {wrong}\n    said:    {case['say']}\n    replied: {said}")
    return "\n".join(lines), len(misses)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=1, help="How often each case is played.")
    parser.add_argument("--at-once", type=int, default=6, help="How many cases are played at the same time.")
    parser.add_argument("--only", help="Play only the cases whose name contains this.")
    args = parser.parse_args(argv)
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set.", file=sys.stderr)
        return 2

    sets = {name: [case for case in load(REQUESTS / name) if not args.only or args.only in case["name"]]
            for name in SETS}
    results = asyncio.run(play_all([case for cases in sets.values() for case in cases], args.runs, args.at_once))
    total = 0
    for name, cases in sets.items():
        lines, misses = report(name, args.runs, [result for result in results if result[1] in cases])
        print(lines)
        total += misses
    slowest = max(((max(seconds), case["name"]) for _, case, _, seconds, _ in results), default=(0, "none"))
    print(f"Model: {os.environ['MODEL_ID']}. Slowest reply: {slowest[0]:.1f} s ({slowest[1]}). Missed: {total}.")
    return 1 if total or not results else 0


if __name__ == "__main__":
    sys.exit(main())
