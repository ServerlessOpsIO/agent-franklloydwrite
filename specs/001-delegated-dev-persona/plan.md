# Implementation Plan: Delegated Dev Persona

**Branch**: `feature/001-delegated-dev-persona` | **Date**: 2026-12-05 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-delegated-dev-persona/spec.md`

**Status**: Phase 0 and Phase 1 design complete. The persona-only change can proceed independently of the future skill; execution acceptance is deferred, not passed. No implementation or live validation was performed during planning.

## Summary

Replace the engineering-advisor role with a development delegate using the existing Markdown persona. The user sets the agenda; the agent invites work when unassigned, acknowledges assignments, asks only necessary questions, and reports actual blockers and completed outcomes. Apply DC6–DC8: keep the production change persona-only; FR-004 and its unsolicited mid-task validation are removed; `/speckit-implement` is the only permitted development execution path, and adding it is out of scope. When the skill is unavailable, report the limitation and do no development work, including in-reply deliverables and read-only development subtasks.

## Technical Context

**Language/Version**: Markdown persona; existing Python 3.14 runtime and tests.

**Primary Dependencies**: Existing Claude Agent SDK, Amazon Bedrock AgentCore, and Slack integration. No new dependencies for the persona; actual development execution requires the separately delivered `/speckit-implement` skill in the deployed agent.

**Storage**: No new state or schema. Follow-ups use existing conversation history where AgentCore Memory is configured.

**Testing**: Existing Pipenv/pytest prompt regression seam and live AgentCore/Slack checks. Separate skill-absent behavior checks from future execution checks that need invocation and outcome evidence.

**Target Platform**: Existing Linux arm64 AgentCore image and Slack integration; direct invocation for branch validation.

**Project Type**: Conversational agent service.

**Performance Goals**: No new latency, throughput, or timed-message target.

**Constraints**: No new skills, tools, permissions, runtime or delivery changes, storage, or deployment components. Preserve trust boundaries, reply metadata, quiet behavior, and existing confirmation safeguards. The persona does not lead guided sessions; shared protocols are unchanged.

**Scale/Scope**: One production persona file; prompt regression coverage at the existing test seam. 3 user stories, 8 acceptance scenarios, 6 functional requirements, and 3 success criteria.

## Constitution Check

- **Before research — pass (no ratified gates):** `.specify/memory/constitution.md` contains unfilled placeholders and examples. No constitutional exception or additional requirement is assumed. The updated spec and existing permissions constrain the design.
- **After design — pass (no violations identified):** The proposal uses existing prompt composition and preserves runtime and trust boundaries. Removal of FR-004 eliminates the prior timed-delivery gate; blocker and completion reporting remain. End-to-end execution checks cannot run until the deployed agent has the future skill; that is a verification dependency, not a reason to expand this change or claim full acceptance.

## Project Structure

### Documentation (this feature)

```text
specs/001-delegated-dev-persona/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/
│   └── conversation.md
└── quickstart.md
```

### Source Code (repository root)

```text
src/agent/persona.md                       # only planned production change
src/agent/prompt.py                         # existing prompt composition, unchanged
src/agent/main.py                           # existing runtime and permissions, unchanged
src/agent/skills/                           # no skill added
scripts/invoke.py                          # existing validation driver, unchanged
tests/unit/test_prompt.py                  # existing seam for regression coverage
```

**Structure Decision**: Use the persona as the sole production policy change. Regression tests only verify prompt policy and composition; the conversational contract adds no API or persisted state.

## Phase 0: Research

[Research](research.md) resolves prompt ownership, deployed skill availability, reporting feasibility, and verification boundaries by repository inspection. No unresolved design clarifications remain.

## Phase 1: Design & Contracts

1. Replace generic advice with delegation. A clear assignment in the first message takes precedence over an invitation. Do not answer unrelated questions or propose work. If a question appears unrelated to an active assignment and its relevance is unclear, ask whether and how it relates; answer if the connection is established, otherwise redirect. Answer assignment-relevant questions using available context, without treating a question as permission to do development outside the skill. Disclose AI identity when asked even without an assignment, but do not start or lead guided sessions.
2. Gate all development on `/speckit-implement` and existing authorization. If available and the assignment is supported, acknowledge and start through the skill. If a required answer is missing, ask a focused question and execute only independent, authorized portions through the skill before the answer; report what remains blocked. If the skill is missing, report the blocker, defer assignment clarification until the skill is available, and do not execute any portion. Do not use another skill, tool, or a text deliverable as a fallback. When a clarification or enabling prerequisite is supplied, reassess the affected portion and resume it only through `/speckit-implement` if it is authorized and no blocker for that portion remains.
3. Keep blocker and completion reporting factual. State what happened (or that nothing was done), what remains blocked, and an enabling prerequisite when known. Stop after reporting a limitation if no enabling prerequisite is known. Report actual completion, even in one reply, and do not propose unrelated follow-up work.
4. Use the [turn model](data-model.md) and [conversation contract](contracts/conversation.md) to guide prompt regression checks and the [quickstart](quickstart.md) split. Once the revised persona is deployed, validate opening, relevance, and blocked/no-fallback behavior without the skill. Defer supported execution, partial execution and resumption, and actual completion checks until the deployed skill is available. Do not infer skill use from generated text.

## Complexity Tracking

Not applicable. No constitutional exception or added architecture.
