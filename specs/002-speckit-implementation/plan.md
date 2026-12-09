# Implementation Plan: Spec Kit Implementation

**Branch**: `feature/002-speckit-implementation` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-speckit-implementation/spec.md`

**Status**: Phase 0 and Phase 1 design complete. No implementation, deployment or live validation performed.

## Summary

Add `sdd-implement` as a conversational workflow that resolves the same spec and GitHub issue from either entry point, verifies both independent Plan checks, and invokes the exact target repository `/specify-implement` command on the issue-type branch. A durable coordinator, isolated checkout runner, and trusted GitHub publisher deliver task-based commits and open the PR only after delivery. Scheduled follow-up attempts bounded corrections for required CI failures, reports optional failures without automatically fixing them, and handles authorized review directives without merging or treating PR text as general instructions.

## Technical Context

**Language/Version**: Python 3.14, with Markdown command/policy and AWS SAM/CloudFormation configuration.

**Primary Dependencies**: Existing `claude-agent-sdk`, Bedrock AgentCore, Slack transport, GitHub App REST interfaces and `boto3`; AWS Fargate isolated runner, Lambda scheduled dispatcher, EventBridge and DynamoDB. No new third-party framework selected.

**Storage**: GitHub for source and review artifacts; DynamoDB for workflow state, due times, leases, and mutation journal; expiring job artifacts for checkout inputs/results. AgentCore Memory remains conversational and is not the workflow source of truth.

**Testing**: Existing Pipenv/pytest, GitHub and AgentCore fakes, simulated clock/ticks and fault injection; opt-in staging proof with a dedicated fixture repository and exact skill.

**Target Platform**: Current Linux arm64 AgentCore service and Slack integration, plus AWS scheduled dispatcher and separate bounded Linux runner.

**Project Type**: Conversational development agent with asynchronous GitHub delivery.

**Performance Goals**: Do not hold a chat request waiting for implementation or CI. First scheduled follow-up at the next due tick (five-minute default cadence under normal operation); bound work per tick, use timeouts and rate-limit backoff. No throughput SLA specified.

**Constraints**: Approved repositories and authenticated users only; immutable evidence IDs/pinned source; no substitutes for the target skill, force pushes, merges, default-branch changes, workflow-write rights, untrusted checkout code in the serving process, or raw credentials in the runner. Do not claim progress or completion from tool intent or agent text alone. Event-driven GitHub follow-up is out of scope.

**Scale/Scope**: One active run per repository/spec, one owned implementation branch and tracked review PR per run, sequential publication per branch. Covers 3 user stories, 14 acceptance scenarios, 13 functional requirements, 4 success criteria.

## Constitution Check

- **Before research — pass, no ratified gates:** `.specify/memory/constitution.md` is an unfilled template. Its commented examples do not impose requirements. Use the feature spec and current runtime/permission boundaries as design constraints.
- **After design — pass, no violations identified:** The design isolates target skill execution and credentials, adds only a scoped route and authorized PR-comment exception, keeps existing document publication and guided sessions unchanged, and specifies failure/replay and end-to-end validation. Staging proof of command availability, runner restrictions and App capabilities is a release gate, not an assertion that those capabilities already exist.

## Project Structure

### Documentation (this feature)

```text
specs/002-speckit-implementation/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/sdd-implement.md
└── quickstart.md
```

`tasks.md` is deferred to the task-generation step.

### Source Code (repository root)

```text
src/agent/main.py                       # existing ingress; route sdd-implement
src/agent/persona.md                    # scope command and feedback exception
src/common/common/slack/agentcore.py     # existing ingress adapter; trusted identity binding
src/common/common/github/app.py         # reuse scoped authentication/transport pattern
src/common/common/spec_implementation/  # planned resolver, coordinator, policy and journal
src/handlers/FollowSpecImplementation/  # planned authenticated scheduled dispatcher
src/spec_runner/                        # planned isolated Claude runner and checkpoint adapter
apps/github/                            # planned separate implementation App permission profile
template.yaml                           # existing infrastructure; new optional resources
tests/unit/spec_implementation/         # planned orchestration, authorization and failure tests
```

**Structure Decision**: Extend the service rather than creating a parallel user interface. Share typed workflow logic between interactive ingress and the scheduled dispatcher. Keep GitHub writes in the trusted coordinator/publisher; keep tool execution in a per-job runner, not the serving agent or the docs publishing module. Add only the required service-to-service IAM, record access, and artifact channels; default disabled until staging capability tests pass.

## Phase 0: Research

[Research](research.md) resolves six design topics: command/runtime integration, evidence and target identity, isolated execution/publication, scheduling and replay, authorization, and validation. All technical design unknowns are resolved to choices. No staging permissions were provisioned or verified.

## Phase 1: Design & Contracts

1. **Resolve and gate (FR-001–FR-005, FR-012–FR-013).** Dispatch the canonical issue or spec request; check both explicit reference directions and issue type before any write. Inspect both Plan checks independently. Prompt with exact reasons on unverified evidence, and persist separate Plan-override and duplicate-resume permissions. After explicit resume authorization, reconcile the owned branch or PR and recorded progress, continue at the next unfinished step without duplicate commits, PRs, or issue updates, and stop with an explanation on mismatch. Pin the inspected `main` revision, validate exact branch and skill, stop on unexplained repository state or conflicting branch ownership.
2. **Execute and deliver (FR-005–FR-008, FR-012).** Record start on the issue before invoking the target command. Feed task checkpoints to the publisher one at a time. Confirm each expected remote update before authorizing the next publication commit. Gate PR creation on all planned tasks and validation being complete and pushed; post the link to the issue. Reconcile ambiguous writes before retry and report any blocker without substituting another skill or claiming success.
3. **Follow up (FR-009–FR-012).** When an authorized review correction is pushed after readiness was reported, post a readiness-pending issue update, then a fresh ready-for-review update after the new head clears the required-check gate. Keep monitoring CI if the PR-opened or ready-for-review issue comment cannot be confirmed. Notify the original requester, reconcile the issue before retrying the comment, and withhold completion until all required milestone comments are confirmed. Recheck current-head required results and authorization from GitHub. Route in-scope required failures (one automatic attempt per check failure, reset only after a pass followed by a later failure) and explicit authorized directives through the same isolated skill and publication gates. Report optional failures without automatically correcting them or blocking completion. Recheck the directive and authority immediately before publishing every review correction, even if its comment is unchanged; do not publish if either is unverifiable. Discard unpublished work for edited, withdrawn, or explicitly superseded directives and evaluate replacements as fresh requests. Report unknown/unfixable checks as blockers, leave pending checks scheduled, and report ready for review only after required checks pass or none apply. Never merge. Track event-based follow-up separately during implementation.
4. **Verify and release.** Use the [data model](data-model.md), [external workflow contract](contracts/sdd-implement.md), and [validation quickstart](quickstart.md). Require a staged smoke test of native issue type, required check discovery, reviewer and write access lookup, actual target skill execution for initial implementation and separately for CI and review corrections, with invocation trace evidence for each mode, isolated artifact exchange and publication under least privilege before enabling the feature. Preserve existing guided-session and publication behavior.

**Pending-check deadline (CHK022).** Persist when required checks first become pending on the current PR head. If they remain pending for six hours, notify the requester and pause scheduled follow-up without claiming completion. Resume only on explicit direction, after reconciling the tracked PR and head.

## Complexity Tracking

No constitutional exceptions. The durable store and scheduled worker are needed to survive bounded chat runs, and the isolation boundary prevents expanding the serving agent's authority to run target code with publication credentials.
