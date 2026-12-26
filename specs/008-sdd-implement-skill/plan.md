# Implementation Plan: Make sdd-implement a Skill

**Branch**: `plan/008-sdd-implement-skill` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

**Input**: `specs/008-sdd-implement-skill/spec.md`, [issue #37](https://github.com/ServerlessOpsIO/agent-franklloydwrite/issues/37)

## Summary

Remove the text parser that answers requests before the model sees them. Add a `sdd-implement` skill and two typed tools: one hands an issue to the existing workflow, the other tells it to resume. The model decides what the person means. Code still decides who is asking, whether the sender named the issue themselves, which spec belongs to it, whether its Plan is merged, and what the requester is told. The coordinator, attempt, delivery, and watch parts of the workflow stay as they are, apart from the changes listed below.

## Technical Context

**Language/Version**: Python 3.14; Markdown for the skill and persona.
**Primary Dependencies**: Existing Claude Agent SDK 0.2.189, PyYAML, boto3, and GitHub App transport. No new dependencies.
**Storage**: Existing DynamoDB table with one new kind of record, and the existing AgentCore Memory state with one new key. No template, index, or IAM change: the runtime may already get, put, delete, and query this table.
**Testing**: pytest with the existing fakes and scripted model; a new repeated evaluation against the real model; one live Slack request after the merge.
**Target Platform**: Existing AgentCore runtime (Linux arm64) and Slack Lambda functions.
**Project Type**: Serverless Slack agent.
**Performance Goals**: The first full reply within 60 seconds (SC-008), inside the Slack worker's existing 100-second attempt limit, now including the model's turn and one more GitHub read for each spec. It is measured in the evaluation and in the live request.
**Constraints**: No model authority over identity, Plan checks, or publication. No change to attempt isolation, credentials, or Slack ingress.
**Scale/Scope**: One issue and at most one hand-over to the workflow for each message.

## Constitution Check

**Before research: PASS.** `.specify/memory/constitution.md` is an unratified template and sets no gates. FR-001 to FR-014 are used as the gates.

**After design: PASS.** The [contract](contracts/skill-and-tools.md) keeps verified identity, scoped GitHub access, and publication in code. The Plan check gets stricter. No violations need justifying.

## Project Structure

### Documentation (this feature)

```text
specs/008-sdd-implement-skill/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/skill-and-tools.md
└── tasks.md                      # made by /speckit-tasks
```

### Source Code (repository root)

```text
src/agent/
├── skills/sdd-implement/SKILL.md   # NEW: when to use it, how to pick the issue, when to ask
├── implementing.py                 # NEW: the tools, bound to one message
├── implementation.py               # route() goes; wiring, wake-up and nudge stay
├── loader.py                       # tells action skills from session skills
├── main.py, prompt.py              # offer the skill, give context, return the workflow's words
├── persona.md                      # what to do with a request
└── skills/README.md
src/common/common/spec_implementation/
├── resolve.py                      # request and confirmation parsing go; two new spec sources
├── start.py                        # request() and resume() are the entrances; Plan refusal
├── own_words.py                    # NEW: did this person name this issue themselves?
├── state.py                        # waiting records; override decision goes
├── evidence.py, github.py          # refusal reasons; files of a pull request
├── wording.py, watch.py            # no exact sentences; resume check
└── README.md
scripts/play_requests.py            # NEW: repeated evaluation
data/requests/{clear,not-requests}.yaml  # NEW
docs/handbook/{01-features,03-configuration,04-architecture,08-slack-app,10-guided-sessions}.md  # where they describe the old way
tests/unit/                         # see "Test changes"
```

**Structure Decision**: Extend the existing modules. The skill sits with the agent's other skills. The new tools are a separate module attached to each message like the existing optional parts, so `main.py` learns no workflow rules.

## Implementation Sequence

Each step leaves the full test suite passing. Steps 1 to 3 can be reviewed before the way in changes.

1. **Find the spec from four sources (FR-012).** In `resolve.py`, add the catalog entry and merged `spec/` and `plan/` pull requests to the two existing sources. Add a paged `pull_files` read to `github.py`.
2. **Refuse without a merged Plan (FR-011).** `start.py` answers a refusal and stores no run. Remove the override decision, sentence, and wording. The check is repeated on resume. Nothing is built for work approved under the old rule, because there is none.
3. **Resume by a structured call (FR-014).** Split `Workflow.handle` into `request(...)` and `resume(...)`, which take over its log event. Record who is waiting on what, and compare what they were shown with what is there now. Applies both to stopped work and to a pull request whose checks stayed pending.
4. **Replace the way in (FR-001 to FR-008, FR-010).** Add the skill, tools, own-words check, context for the model, and the fixed reply. In the same change, remove `implementation.route` and its call. There is never a release with two ways in, or with none.
5. **Remove what is left (FR-013).** Delete the request and confirmation parsers, `Please work on` usage text, and old guidance. Update the persona, README, and handbook.
6. **Prove it.** Run the evaluation, and check all existing specs against their issues. After the merge, send one live request. See [quickstart.md](quickstart.md).

## Test changes

Baseline before this feature: **2,596 passed, 9 skipped**. SC-004 is met by comparing against it.

| Tests | What happens | Why |
|---|---|---|
| `test_issue_candidates.py` (21 functions) | Removed | They test only the parser. Their inputs become evaluation cases; the link destination and label cases also become `own_words` tests. |
| `test_route.py` (35 functions) | Rewritten against the tools | Same safeguards (verified sender, own words, wake-up kept apart, logs), new entrance. |
| `test_entry_contract.py`, `test_start_scenarios.py`, `test_state.py`, `test_wording.py` | Override cases expect a refusal; resume cases call `resume` | FR-011, FR-014 |
| Every other file that starts a run with `workflow.handle(...)` or an old-style message, including `conftest.py` and `test_whole_way.py` | Only the call changes, through one shared test helper. Expected results are not edited. | The entrance is now structured |
| `test_wording.py`, and notices elsewhere that quote the old phrases | Only the wording changes | FR-013 |
| `test_prompt.py`, `test_skills.py` | Updated for the persona and the new kind of skill | FR-001 |

`tasks.md` must include a step that lists every removed or changed expectation, with its requirement, in `validation.md`.

## Risks

| Risk | What limits it |
|---|---|
| The model picks the wrong issue | The own-words check, the open-issue check, the spec and Plan checks, and the evaluation |
| The model drops a condition or an extra instruction and starts anyway | The skill says to start nothing, and the evaluation has cases for both. Code cannot check it. |
| The model says work started when it did not | When the workflow answers, its words are the whole reply. When it was not called, only instructions and the evaluation guard against this. |
| The own-words check refuses a clear request, such as "issue five" | The agent asks for the number, and the evaluation counts it as a failure to be looked at |
| A spec or plan pull request mentions another issue, and that issue then matches two specs | The workflow stops and names both. None do so today ([research](research.md#4-finding-the-spec)). |
| The own-words check passes on an unrelated number in the sender's own messages | The check only keeps other people's text out. It does not prove what the sender meant: the model decides that, and the evaluation measures it. |
| The first real Slack request is on the live agent | Only the `main` stack is connected to Slack. The tests and the evaluation must pass, and the branch must deploy cleanly, before the merge. The live request follows at once, and a failure is reverted or fixed. |

## Complexity Tracking

Not applicable; there are no constitution violations.
