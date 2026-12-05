# Implementation Plan: Delegated Dev Persona

**Branch**: `feature/001-delegated-dev-persona` | **Date**: 2026-12-05 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-delegated-dev-persona/spec.md`

**Status**: Phase 0 and Phase 1 documented; **ERROR — full implementation acceptance blocked**. Persona changes cannot deliver the unsolicited intermediate reply required by FR-004/SC-003 on the existing single-response runtime. Do not advance this plan as implementation-ready without resolving that conflict.

## Summary

Replace the engineering-advisor persona with a development delegate that invites assignments, acts within existing capabilities, asks focused questions only when needed, and reports real outcomes without steering. Use the existing Markdown persona and prompt composition. Preserve the relevant runtime boundaries and use prompt regressions plus live conversation checks; separate the feasible persona behavior from the stage-timed delivery gap.

## Technical Context

**Language/Version**: Markdown persona; Python 3.14 runtime and tests.

**Primary Dependencies**: Existing Claude Agent SDK and Amazon Bedrock AgentCore, with Slack as an existing delivery surface. No additions.

**Storage**: No new state or schema. Follow-ups use existing conversation history when AgentCore Memory is configured.

**Testing**: pytest through Pipenv for prompt regressions and unit suite; live AgentCore and Slack transcripts for observable behavior.

**Target Platform**: Linux arm64 AgentCore image; existing Slack integration and direct invocation tool.

**Project Type**: Conversational agent service.

**Performance Goals**: No new latency or throughput target. The timing gate is relative to stage completion, not elapsed time; no periodic updates.

**Constraints**: Persona-only behavior. No new development capabilities, permissions, tools, skills, transport, background tasks, or protocol changes. `/speckit-implement` is out of scope. Always report what actually happened.

**Scale/Scope**: One persona file and existing prompt-focused tests; no new deployable component. Acceptance covers 3 stories, 7 functional requirements, and 4 success criteria.

## Constitution Check

- **Pre-research: no ratified gates found.** `.specify/memory/constitution.md` contains unfilled placeholders and illustrative comments, not enforceable project principles. No constitutional exception assumed. Source constraints come from the feature spec and existing permission boundaries.
- **Post-design: no constitutional violations identified.** The proposed prompt approach preserves trust and authorization rules and keeps tests at existing seams. No new component or dependency is justified.
- **Separate scope/feasibility gate: ERROR.** A single inbound invocation yields one final model reply; neither the AgentCore caller nor the Slack worker forwards intermediate model output. FR-004/SC-003 cannot be accepted with the stated persona-only scope. FR-003's content can be supplied in one reply, but if the focused question must be visible before independent execution begins, that ordering also needs delivery support. Do not count in-reply text as separate timed messages. Resolve the scope or acceptance criteria before claiming full conformance.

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
src/agent/persona.md                          # planned persona change
src/agent/prompt.py                            # existing prompt composition, unchanged
src/agent/main.py                              # existing invocation/permission boundary, unchanged
src/common/common/slack/agentcore.py            # existing single-response client, unchanged
src/handlers/AnswerSlackMessage/function.py    # existing Slack delivery, unchanged
scripts/invoke.py                             # existing validation driver
tests/unit/test_prompt.py                      # planned regression coverage
```

**Structure Decision**: Keep the role policy in the existing persona; no new implementation path or state. The conceptual model explains behavior, and the contract describes text and timing without adding a wire schema.

## Phase 0: Research

See [research.md](research.md) for decisions and evidence on prompt ownership, permission limits, progress delivery, and validation. The relevant technical unknowns are resolved by repository inspection; the delivery conflict is a known blocker, not an open technical guess.

## Phase 1: Design & Contracts

1. Rewrite the advice-oriented role as delegation. Treat a substantive request to produce work as an assignment even when phrased as a question; reserve the invitation for unassigned conversation. Answer only assignment-relevant questions. Do not start unsolicited discovery or suggest additional tasks.
2. For a supported assignment, acknowledge and take the first permissible action. For ambiguity, ask the smallest question that unblocks the dependent part, proceed only on independent assigned work, and report what remains blocked. Preserve the existing tool and guide boundaries; do not start a guided session to simulate doing development work.
3. State the first completed work-stage progress rule, even for read-only stages, as desired behavior. For completion or blockage, report what actually happened. If the assignment is unsupported, state a prerequisite only if it would enable the work; otherwise stop. These instructions do not create an intermediate delivery path.
4. Extend prompt regression coverage for the new role and unchanged protections. The existing test against guided-session vocabulary rejects the literal word `stage`; distinguish ordinary work stages from guided-session directives in the assertion, or use equivalent persona wording without weakening the guard. Validate response semantics using [quickstart.md](quickstart.md), and keep the blocked delivery case visible.

See [data-model.md](data-model.md) for conceptual turn states and [contracts/conversation.md](contracts/conversation.md) for the user-facing contract.

## Complexity Tracking

No constitutional exception or additional architecture approved. The unresolved delivery requirement is tracked as a gate failure, not a justified expansion of scope.
