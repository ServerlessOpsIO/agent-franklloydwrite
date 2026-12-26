# Research: Make sdd-implement a Skill

Findings come from reading this repository, running its tests, a throwaway test of the SDK, and reading the GitHub records of `agent-franklloydwrite` and `agent-hldie`.

## 1. A skill that is not a guided session

- **Decision**: Put `sdd-implement` in `src/agent/skills/`. Mark it in its front matter with `metadata.kind: action`. The loader returns action skills apart from session skills.
- **Rationale**: Today every skill must have a `session.yaml`, and having one turns on all the session guidance and tools. The agent has none and should not gain sessions through this feature. An explicit mark keeps the check that a session skill with a missing file stops the agent from starting.
- **Evidence**: A throwaway test ran the real SDK program with a scripted model and a skill with no `session.yaml`. The skill was listed, its instructions were loaded through the Skill tool, and a tool received `owner`, `repo`, and `issue_number` as separate values.
- **Alternatives considered**: Persona text and tools with no skill: not what was asked for. Treating a missing `session.yaml` as the mark: a broken session skill would load silently.

## 2. Who decides what

- **Decision**: The model reads the message and calls `start_implementation(owner, repo, issue_number)`. Code checks the signed sender, the form of the values, and that the sender named the issue.
- **Rationale**: The parser was used both to understand the request and to keep other people's text out. Only the first should move to the model. The agent is given earlier messages from other people in the thread, so an instruction alone would not hold the rule in FR-007.
- **The own-words check**: It takes the sender's own signed messages in this conversation and asks whether the issue number and the repository's name occur in them. If the owner is not there, it must be the deployment's own `GITHUB_ORG`, as FR-002 says. For a Slack link, only the destination is looked at, which also enforces FR-006. It checks a choice the model already made. It never decides whether a message is a request, and no format is required. It keeps other people's text out, and does not prove what the sender meant: an unrelated "5" of their own would pass. Judging that is the model's part, and the evaluation measures it.
- **Alternatives considered**: Instructions only: another person's text could choose the target. Checking only the current message: the answer "12" to "which issue in shop?" would fail, and so would "OK, implement it" about an issue they had just named.

- **Conditions and extra instructions**: The workflow takes an issue and nothing else, so it cannot carry these. The skill tells the model to start nothing and say why. Code cannot check this, so the evaluation measures it.

## 3. What the requester is told

- **Decision**: When the workflow has answered, its text is the whole reply. The model's words after it are not sent. If the model fails after the workflow answered, the workflow's text is still sent.
- **Rationale**: FR-010. The same holds when saving the conversation fails. It also avoids retrying a message whose work is already queued.
- **Limit**: When the workflow was not called there is nothing to fix the reply to. The skill, the persona, and the evaluation cover that case.

## 4. Finding the spec

- **Decision**: Use all four sources in FR-012. Read the catalog annotation `serverlessops.io/spec-issue` at the same pinned commit of `main` as everything else. For pull requests, use those the issue already links to (its text, comments, or timeline) that are merged into `main` from this repository's `spec/` or `plan/` branches, and collect the spec directories they changed.
- **Evidence**: All 18 such pull requests in the two repositories changed exactly one spec directory. Pull requests #29 (three) and #35 (two) here show why others are left out. Applying the rule to the live records of this repository's eight issues with specs matched each to one spec with no conflict. Issues 26 and 32 name no spec in their text, so today's rule would refuse them. `agent-hldie` issue 5 is matched by both new sources: its catalog entry and pull requests #6 and #7. Issue 1 there was checked by catalog entry only.
- **A catalog file that cannot be understood** names no issue. It does not stop other specs. A file GitHub could not give stops the request, as for every other source.
- **One spec, several issues**: This is checked across the repository with the text, `Related Issue`, and catalog sources. Pull requests are looked at only for the issue asked about. Doing it for every issue would mean reading every issue's timeline on each request. The specification records this limit in FR-012.
- **Cost**: One more read for each spec, and two for each linked `spec/` or `plan/` pull request. This is small for the repositories in use. The existing limit of 300 specs is kept.

## 5. No Plan, no work

- **Decision**: An unverified Plan is a refusal with no stored run. A check that failed and one that could not be made are worded apart.
- **Existing runs**: The owner confirmed that no work approved with the old override is in progress. Nothing is built for it.

## 6. Permission to resume

- **Decision**: When the workflow asks, it writes a small record under the requester that points at the run. With each message, the agent is told what is waiting for that sender. The model calls `resume_implementation(owner, repo, issue_number)` when they plainly agree.
- **Rationale**: One of the two questions is posted by the schedule and not by the conversation, so the model never saw it. The record also lets code check that a question is outstanding, and for whom.
- **No infrastructure**: The table's existing keys and the runtime's existing permissions are enough.
- **What was shown**: For stopped work, the existing revision of the branch and pull requests. For a paused pull request, the head it paused at. A difference means asking again.
- **Alternatives considered**: Keeping it in the conversation's memory: it would miss the scheduled question. Scanning the table: grows with every run, and needs a new permission.

## 7. Evaluation

- **Decision**: `scripts/play_requests.py` runs the real agent code with the configured model against a stand-in for the workflow that records calls. It runs each case three times, several at once.
- **Rationale**: It measures the model's judgement without writing to GitHub or starting work. It needs an Anthropic API key, and costs at least 105 short conversations each time.
- **Alternatives considered**: Playing against the deployed agent: clear requests would start real work.

## 8. Deployment

- **Finding**: A push of code to a branch deploys a stack of its own, apart from the live agent. Only the stack from `main` is connected to Slack (`ConnectSlack` in `template.yaml`).
- **Decision**: Before the merge, the tests, the evaluation, and the branch's deployment must pass. The live request in SC-005 follows straight after the merge.
- **Alternatives considered**: Connecting a branch's stack to Slack: it needs manual setup for each branch, which the owner does not want.
