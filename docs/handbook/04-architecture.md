# Architecture

## AWS resources

| Resource | Type | Purpose |
| --- | --- | --- |
| `AgentRuntime` | `AWS::BedrockAgentCore::Runtime` | Runs the agent's container image. HTTP protocol, public network mode, IAM authorization. |
| `AgentExecutionRole` | `AWS::IAM::Role` | What the agent may do: write its logs, traces and metrics, pull its image, use its memory and read its secrets. |
| `AgentMemory` | `AWS::BedrockAgentCore::Memory` | Keeps each conversation as the SDK holds it, and its session record, so the agent can continue a session. |
| `AnthropicApiKeyStore` | `AWS::SecretsManager::Secret` | The Anthropic API key, readable only by the agent. |
| `GitHubAppKeyStore` | `AWS::SecretsManager::Secret` | The private key of the agent's GitHub App, and the only copy in the stack. Exists only once the app's client ID and key are both given. Readable by the agent and, where spec implementation is on, by its two coordinator functions. |

The model is not an AWS resource. The agent calls the Anthropic API over the internet, which
the runtime's public network mode allows.

The stack deployed from `main` also has the Slack receiving service, once the Slack app's
secrets exist. A branch stack does not.

| Resource | Type | Purpose |
| --- | --- | --- |
| `RestApi` | `AWS::Serverless::Api` | The public address Slack sends events to, defined in `openapi.yaml`. Throttled; access log only. |
| `SiteCertificate` | `AWS::CertificateManager::Certificate` | Certificate for the hostname, validated through the hosted zone. |
| `SlackSigningSecretStore`, `SlackBotTokenStore` | `AWS::SecretsManager::Secret` | The two Slack secrets, filled at deployment from GitHub secrets. Each is readable only by the functions that use it. |
| `ReceiveSlackEventFunction` | `AWS::Serverless::Function` | Checks Slack's signature, answers Slack, queues the message. |
| `SlackMessageQueue` | `AWS::SQS::Queue` (FIFO) | Messages waiting to be answered, one group per Slack thread. |
| `AnswerSlackMessageFunction` | `AWS::Serverless::Function` | Asks the agent and posts the reply in the thread. |
| `SlackHeldBackQueue` | `AWS::SQS::Queue` (FIFO) | Messages the worker did not finish. |
| `CleanUpSlackMessageFunction` | `AWS::Serverless::Function` | Posts the apology if one is owed and removes the eyes reaction. |
| Three log groups | `AWS::Logs::LogGroup` | One per function, kept 30 days. The API's access log is kept 7. |

How a message travels through these is in [Slack messaging](09-slack-messaging.md).

A stack with spec implementation turned on also has that workflow's resources. Every stack CI
deploys has it on.

| Resource | Type | Purpose |
| --- | --- | --- |
| `SpecImplementationTable` | `AWS::DynamoDB::Table` | The workflow's records. Kept when the stack is deleted. |
| `SpecImplementationTickRule` | `AWS::Events::Rule` | Fires every 5 minutes, to follow the runs under way. |
| `SpecImplementationQueuedRule` | `AWS::Events::Rule` | Fires when the agent says it has queued a run, so that work begins at once. |
| `FollowSpecImplementationFunction` | `AWS::Serverless::Function` | Wakes the agent, and can do nothing else. It cannot read a record, GitHub or Slack. |
| `SpecImplementationIngressSecret`, `SpecImplementationWakeupSecret` | `AWS::SecretsManager::Secret` | Made by the stack. One proves which person Slack said wrote a message, the other that a wake-up is that function's. |

The work itself is done in the agent's runtime. A repository's own code runs there in a
sandbox, with no credential and out of reach of the agent. The Slack functions are not given
the GitHub App. See the
[operator's page](../../src/common/common/spec_implementation/README.md).

The image repository is not in the template. The workflows create it in the CI/CD account as
`<owner>/<repository>` and apply `.github/workflows/ecr-policy.json`, which lets principals in
the AWS organization pull from it.

Sessions end after 5 idle minutes and live for at most 30 (`LifecycleConfiguration`). Raise
both for agents that run long tasks. Where spec implementation is turned on, a session may
live for 3 hours, and one that is at work on a spec is not idle.

## Repository layout

```text
src/agent/            # The code that ships in the image
├── persona.md        # Who the agent is and the rules that always hold. Yours to write.
├── skills/           # One folder for each skill: sdd-implement, and the sessions you write
├── .claude-plugin/   # Makes the skills folder a plugin, which is how the SDK finds skills
├── main.py           # Entry point: input checks, one request through the SDK, logging, errors
├── prompt.py         # Builds what the model is told: the system prompt, and the record
├── loader.py         # Checks the skills of both kinds, and reads the session files, at the start
├── memory.py         # Keeps the agent's state and the SDK's conversation in AgentCore Memory
├── repositories.py   # Reading repositories: gives the agent the two reading tools
├── repositories.md   # How to read a repository, for the model
├── publishing.py     # Publishing to GitHub: its tools, and what the model is told
├── publishing.md     # How to offer and carry out a publication
├── publish.py        # The branch, the path and the words of a pull request
├── implementing.py   # Implementing specs, in a conversation: the sdd-implement skill's two tools
├── implementation.py # Implementing specs: the workflow as it is wired here, and the wake-up
├── direct_execution.py  # Makes one attempt at a repository's command, and ends it
├── sandbox.py        # What keeps an attempt apart from the agent, and the check that it does
├── mediation.py      # An attempt's only ways out: to the model, and to the public internet
├── attempt/          # What runs inside the sandbox
└── Dockerfile        # arm64 image, non-root user, port 8080
src/common/common/    # Code the agent shares with the Slack functions. Copied into the image.
├── session/          # The session engine. A new kind of session needs no change here.
│   ├── guide.md      # How any session is led: stages, hints, notes, quiet, finishing
│   ├── schema.py     # Reads a skill's session.yaml
│   ├── record.py     # The session record and the rules code keeps
│   ├── tools.py      # The tools the model calls, some made from session.yaml
│   ├── summary.py    # The record as text for the model
│   └── render.py     # The written document and the facilitator's notes
├── slack/, model/, util/  # What the Slack functions use, packaged with each
├── github/           # All of the agent's GitHub code
│   ├── public.py     # Reads GitHub with no credential
│   ├── reading.py    # The tools that read public repositories of one organisation
│   ├── app.py        # Acts on GitHub as the agent's own app
│   └── pulls.py      # The steps of opening a pull request
├── spec_implementation/  # Implementing specs: what is decided, kept, published and told
data/requests/        # Messages that ask for an issue to be implemented, and ones that do not
data/sessions/        # Fixed sessions to play against the deployed agent. You add them.
src/handlers/         # The Lambda functions of the Slack receiving service
├── ReceiveSlackEvent/    # function.py and the requirements.txt packaged with it
├── AnswerSlackMessage/
├── CleanUpSlackMessage/
└── FollowSpecImplementation/  # Not Slack's: the schedule's call, where specs are implemented
data/handlers/        # Sample events and schemas for the functions
openapi.yaml          # The one route of the public address
apps/slack/           # The Slack app's definition
scripts/slack_app/    # The program that applies the definition to Slack
Pipfile               # Dependencies: the agent's in [packages]; test tools and what the
                      # functions import in [dev-packages]
apps/github/manifest.json  # The agent's one GitHub App: its name and the permissions it asks for
scripts/github_app_setup.py  # Creates the app and stores its client ID and key
Pipfile.lock          # Exact versions that CI and the image install
.dockerignore         # Limits the Docker build context to the Pipfile and src/agent/
tests/unit/           # Unit tests; never packaged
scripts/invoke.py     # Send a deployed agent one message
scripts/play_session.py  # Play a fixed session against a deployed agent and check it
scripts/play_requests.py # Play data/requests/ to the model and check what the agent takes up
template.yaml         # Runtime, execution role, memory, the API key's secret; the Slack
                      # receiving service
cfn-parameters.json   # Deployment parameters
cfn-tags.json         # Resource tags
.github/workflows/    # Branch and main workflows, image repository policy
```

## Request flow

1. A caller invokes the runtime with IAM credentials. Callers without
   `bedrock-agentcore:InvokeAgentRuntime` on the runtime are rejected by the service before the
   agent runs.
2. `main.py` reads the request ID and session ID, trims the prompt and applies the empty and
   length checks. A failed check returns an `input_rejection` without calling the model.
3. It reads the agent's state, which holds the session record, from AgentCore Memory, and
   starts the SDK's program for this request. The SDK asks `memory.py` for the conversation
   so far and carries it on.
4. The SDK's program calls the model on the Anthropic API, and calls back into `main.py`
   for the agent's tools and for three hooks:
   - with the person's message, a hook gives the model the session record and the current
     stage's guidance;
   - before a tool runs, a hook refuses it when it is not on offer for the record as it
     stands;
   - after a tool has run, a hook gives the model the record again if the tool changed it.
     A tool call that changes the stage changes what is on offer for the very next call.
5. The SDK hands each part of the conversation to `memory.py` as it goes, tool calls and
   their results included. When the model has replied, the state is saved. A conversation
   that grows too long for the model is shortened by the SDK.
6. It writes one log record and returns the reply, with any documents the tools attached.
7. Any failure returns HTTP 500 with a generic message. Details go to the log. The state
   is not saved, so what the message had led the agent to record is undone, and what the
   message left in the conversation is deleted when the conversation is next read.

### A request to implement an issue

Where spec implementation is on, such a request goes the same way as any other message: no
text is looked for before the model reads it. Three things are added:

1. The model is told, with each message, which questions of the workflow are waiting for the
   person who is writing.
2. It takes up the `sdd-implement` skill and hands over the owner, repository and number of
   one issue with `start_implementation`, or answers a question with `resume_implementation`.
   `implementing.py` then checks what a model must not decide: that the sender is verified
   and signed for by the Slack receiving service, that they named the issue in their own
   messages, and that one message hands over once.
3. What the workflow answers is the whole reply, exactly as it gave it. It is sent even when
   the model fails afterwards or the state cannot be saved, because the work is queued by then.

The Plan checks, permission to go on, and everything after them are the workflow's own code,
in `src/common/common/spec_implementation/`.

### What the SDK adds that the agent does not write

The SDK's program is Claude Code. The agent turns off everything of it that works on a
machine, but two things of its own still reach the model on every request:

- one sentence before the agent's system prompt, saying the model is an agent built on the
  Claude Agent SDK;
- a short note of the environment: the folder the program runs in, the platform, the
  model's name and today's date.

Skills are also listed by the program, in its own words, from each skill's `name` and
`description`.

## Invoke interface

Operation: `InvokeAgentRuntime`, signed with IAM (SigV4), on the stack's `AgentRuntimeArn`
output. `runtimeSessionId` must be 33 to 256 characters.

Request body:

```json
{ "prompt": "What can you do?", "speakerName": "Ana Souza" }
```

| Field | Type | Required | Rules |
| --- | --- | --- | --- |
| `prompt` | string | yes | Trimmed. Must not be empty. At most `MaxPromptChars` characters. |
| `actorId` | string | no | Separates conversations in memory; `default` when absent. Everyone in one conversation must send the same value, or each gets a conversation of their own. |
| `speakerName` | string | no | Who wrote the message. It is cleaned and given to the model, and the person becomes a participant of the session. `Someone` when absent. |
| `conversationType` | string | no | `direct_message` (the default) or `channel_thread`. Only in a channel thread may the agent stay quiet. |
| `addressed` | boolean | no | Whether the message was put to the agent. `false` allows it to stay quiet during a session in a channel thread. |
| `messageId` | string | no | The same on a second attempt at one message, so that what the message leads to is recorded once. |
| `threadEndsAt` | string | no | For a channel thread: when it stops being answered, as an ISO 8601 time. The agent says it in the opening and warns when a day is left. |

Response body:

```json
{ "kind": "answer", "text": "...", "requestId": "0f6c1a52-...",
  "documents": [{ "filename": "review-login-service.md", "title": "Review: Login service", "markdown": "..." }] }
```

`documents` is present only when the reply carries some.

| Situation | HTTP | `kind` |
| --- | --- | --- |
| The agent replied | 200 | `answer` |
| The agent judged that the message needed nothing from it | 200 | `no_reply` |
| Empty, missing or over-length prompt | 200 | `input_rejection` |
| The agent could not reply | 500 | `error` |
| Body is not valid JSON | 400 | n/a, returned by the runtime SDK |
| Caller lacks permission | 403 | n/a, `AccessDeniedException` from the service |

The reply is one JSON document, not a stream.
