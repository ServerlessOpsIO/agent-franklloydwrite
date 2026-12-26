# Common tasks

## Validate and deploy changes

```bash
pipenv install --dev
pipenv run test-unit
sam validate --lint
```

Push the branch. The `Branches` workflow tests, builds and deploys a stack for it. Merge to
`main` to deploy the `main` stack.

## Run the agent locally

Needs an Anthropic API key in `ANTHROPIC_API_KEY`. Without `MEMORY_ID` the agent keeps
nothing between requests, so each message begins a new conversation.

```bash
cd src/agent
MODEL_ID=claude-opus-5-5 pipenv run python main.py
```

In another terminal:

```bash
curl -s localhost:8080/ping
curl -s -X POST localhost:8080/invocations \
  -H 'Content-Type: application/json' \
  -d '{"prompt": "What can you do?"}'
```

## Ask the deployed agent

```bash
export AGENT_RUNTIME_ARN=$(aws cloudformation describe-stacks \
  --stack-name <repository>-<branch slug> \
  --query "Stacks[0].Outputs[?OutputKey=='AgentRuntimeArn'].OutputValue" --output text)

uv run --with boto3 scripts/invoke.py "What can you do?"
```

To hold a conversation, send every message with the same `--session-id` and a `--speaker`.
Documents in a reply are saved to the current folder.

```bash
SESSION=$(uuidgen)-$(uuidgen)
uv run --with boto3 scripts/invoke.py --session-id $SESSION --speaker "Ana Souza" "What can you help us with?"
```

## Change who the agent is and what it does

Edit `src/agent/persona.md`. It is the agent's initial prompt: who it is, what it does, how
it speaks and the rules that always hold. While the agent has no skill that leads a
session, it is the whole of its system prompt. Add a test to `tests/unit/test_prompt.py` for each rule it must keep.

## Give the agent a skill

A skill of this kind has the agent lead people through a structured session and give them a written
document. The project has none yet. Add one as a folder under `src/agent/skills/`;
[Guided sessions](10-guided-sessions.md#writing-a-skill) says how. How any session is led
is in `src/common/common/session/guide.md`.

## Play a fixed session

Once the agent has a skill and you have written a fixed session for it:

```bash
export AGENT_RUNTIME_ARN=<as above>
pipenv run play-session
```

See [Guided sessions](10-guided-sessions.md#playing-a-fixed-session).

## Check that the agent understands requests

Do this after changing the model, `src/agent/persona.md` or
`src/agent/skills/sdd-implement/SKILL.md`. It plays the messages in `data/requests/` to the
model and reports any that the agent took up wrongly, or did not take up:

```bash
export ANTHROPIC_API_KEY=<a key>
pipenv run play-requests --runs 3
```

It runs the agent's code on your computer with a stand-in for the workflow, so no work is
started and nothing is read from GitHub. Three runs are about 200 messages to the model. Add a
message to the files when the agent misunderstands one.

## Change the model

Set `ModelId` in `cfn-parameters.json` and deploy. It must be the name of a Claude model on
the Anthropic API, which starts with `claude-`. Confirm the API key's organization may use
the model first.

The rest of the name is not checked. A mistyped value that still starts with `claude-`
deploys and then fails at the first request.

A model of another provider, or a Claude model on Amazon Bedrock, is not a change of this
parameter: the agent's loop is the Claude Agent SDK's, and the template grants no
permission for a model on AWS.

## Change how much the model reasons

Set `ReasoningEffort` in `cfn-parameters.json` and deploy. The values are `default`,
`low`, `medium`, `high`, `xhigh` and `max`. `default` leaves the choice to the model.
Reasoning is billed as output, so lower levels cost less and answer sooner.

## Give the agent a tool

A tool that records what participants give in a session needs no code: name the kind of
entry in the skill's `session.yaml` and the tool is made from it. See
[Guided sessions](10-guided-sessions.md#the-session-file).

For any other tool, write a function with type hints and a docstring that describes it and
its arguments, and add it to `OWN_TOOLS` in `src/agent/main.py` under the name the model
should call it by. The function may be `def`, not `async def`: it is run on a thread, one
tool at a time. It is offered on every call to the model, in and out of a session. The
model sees it as `mcp__session__<name>`. Say when to use it in the skill or in
`src/common/common/session/guide.md`. If the tool calls an AWS
service, add a statement to `AgentExecutionRole` in `template.yaml` scoped to the resources
it uses. What a tool is given and what it answers must not be logged.

## Grant a caller access

Give the caller's role `bedrock-agentcore:InvokeAgentRuntime` on the stack's `AgentRuntimeArn`
output.

## Change the SDK's version

The Claude Agent SDK is pinned in the `Pipfile`, and each version brings one version of the
Claude Code program. What that program sends to the model besides the agent's own words
can change between versions, so run the unit tests after changing it: they run the real
program, and `tests/unit/test_main.py` checks what the model is sent.

## Add a dependency

Add it, pinned, to `[packages]` in the `Pipfile`. Use `[dev-packages]` for tools that are not
needed in the image. Then run `pipenv lock` and commit `Pipfile.lock` with the `Pipfile`.

## Continue or separate conversations

Requests that share a `runtimeSessionId` and `actorId` continue one conversation, and with it
one session. Send a new session ID to start a new one. The conversation and the session
record expire after `MemoryEventExpiryDays`, each event that many days after it was
written: a conversation that is still in use after that long loses its oldest part first.
