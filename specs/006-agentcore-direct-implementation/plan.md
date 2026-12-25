# Implementation Plan: AgentCore Direct Implementation

**Branch**: `feature/006-agentcore-direct-implementation` | **Date**: 2026-12-25 | **Spec**: [Merged specification](spec.md)

**Input**: `specs/006-agentcore-direct-implementation/spec.md`

## Summary

Keep the existing signed Slack-to-GitHub issue entry, Plan and authorization rules. Replace the Fargate runner with execution owned by the existing AgentCore Runtime: accept and queue promptly, then let a scheduled service-only wake-up advance durable runs. Run the repository's Spec Kit implementation command in a verified isolated context inside AgentCore. Keep the trusted publisher, issue milestones, check and correction logic, and one-PR semantics. Add persistent Slack notice delivery for readiness, withdrawal, and renewed readiness, with safe bounded retries. Remove runner-only infrastructure and configuration; no migration or fallback for old jobs.

## Technical Context

**Language/Version**: Python 3.14; Linux arm64 agent container; AWS SAM/CloudFormation.

**Primary Dependencies**: Existing Bedrock AgentCore SDK/runtime, Claude Agent SDK/Anthropic model, AWS SDK and DynamoDB; shared GitHub App and Slack integration. Exact new image packages, command isolation and any model mediation dependencies are open pending manual validation ([RT-1 and RT-2](research.md#runtime-prerequisites--open-pending-manual-testing)).

**Storage**: Existing DynamoDB workflow records, lease epochs, due index and journals; GitHub is authoritative for published commits, PRs, issue milestones and check status. Add notice delivery metadata; keep checkout and proposals attempt-local in the initial design. Durable recovery bounds are open (RT-3).

**Testing**: pytest with existing stand-ins and infrastructure assertions; SAM lint plus manual Slack-connected AgentCore validation against a disposable approved repository.

**Target Platform**: Existing single AgentCore Runtime deployment, existing Lambda Slack integration, and an IAM-scoped scheduled wake-up. Live runtime service access and invocation limits are open (RT-3 and RT-4).

**Project Type**: Python conversational agent with AWS serverless integration.

**Performance Goals**: No command/CI latency in Slack admission; preserve existing scheduled check follow-up and bounded backoff. Bound attempt runtime, concurrent leases and workspace sizes based on RT-3; no new throughput SLA inferred.

**Constraints**: FR-008 isolation covers subprocesses and both correction modes; general outbound network access is allowed. No widening GitHub rights, writing protected paths/branches, force-push, merge or adoption of unrelated work. No Slack completion on unverified prerequisites and no notice retry on uncertain delivery. No separate runner or fallback.

**Scale/Scope**: One authorized issue/spec per request, one logical writer per run and one owned PR for a successful fresh request. Keep issue-driven admission and unrelated guided-session/document publishing flows unchanged.

## Constitution Check

*Pre-research:* `.specify/memory/constitution.md` is an unratified placeholder with no concrete principles or gates. No constitutional violations identified; the merged specification and retained compatibility contracts supply the implementation gates.

*Post-design:* Pass at the design level. The design preserves existing authorization, branch/write guards, ordered publication, milestones, checks, explicit resume, and review authority; introduces no second runner or broader app permissions; and distinguishes Slack delivery from GitHub readiness. **Rollout gate remains open** until the four runtime probes pass. Failure to demonstrate isolation, lifecycle or another necessary capability blocks rollout; it is not an approved exception. No implementation or staging checks were run in this phase.

## Project Structure

### Documentation (this feature)

```text
specs/006-agentcore-direct-implementation/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/
│   └── direct-implementation.md
└── quickstart.md
```

`tasks.md` belongs to the next Spec Kit step and is not generated here.

### Source Code (repository root)

```text
src/
├── agent/                               # main.py, implementation.py, Dockerfile; direct execution boundary
├── common/common/
│   ├── spec_implementation/             # admission, state, publisher, checks, review, new notice ledger
│   └── slack/                           # workflow-specific single-attempt notice adapter
├── handlers/
│   ├── AnswerSlackMessage/               # existing signed conversation entry, compatibility coverage
│   └── FollowSpecImplementation/       # scheduled wake-up caller only; retire broker handler
└── spec_runner/                        # remove package and image
tests/unit/                             # existing tests; replace runner-only cases with direct seams
template.yaml                           # keep shared controls, remove runner resources/grants
docs/handbook/                          # update live architecture/configuration and operations
```

**Structure Decision**: Keep orchestration and policy in the shared `spec_implementation` package and bind it in `src/agent/`. Keep scheduling outside the conversational request but keep command execution and workflow authority inside AgentCore. No new deployable executor or public endpoint. Preserve historical feature specs; update current operational docs and deployment configuration at implementation time.

## Phase 0 — Research

[Research](research.md) records five decisions covering scheduling, isolation, state/GitHub delivery, Slack retries, and runner removal. Four runtime prerequisite groups remain explicitly pending manual testing as requested; repository inspection did not establish the supported in-runtime isolation mechanism, packages or operational bounds.

## Phase 1 — Design and implementation sequencing

1. **Establish direct execution and trigger boundary (FR-002, FR-008).** Define the trusted runtime wake-up and lease lifecycle. Prototype and manually verify capability probes using audited fixtures; scope the wake-up role separately from the runtime's service permissions. Do not let an unverified Slack/runtime payload choose work. Block before launching a repository command if the isolation boundary cannot be enforced. Apply the same boundary to check and review corrections.
2. **Preserve admission and delivery (FR-001, FR-004, FR-005).** Reuse `identity`, `resolve`, `start`, `checkpoints`, `publisher`, `delivery`, `pull_requests`, `journal`, `checks`, `watch`, and `review` policy where applicable. Replace `jobs`/`broker` transport dependencies with a direct executor/result seam. Keep task evidence, confirmed parent ordering, explicit resume and journal reconciliation; confirm lease ownership before privileged writes. A process interruption must not repeat already published work or let stale results through.
3. **Add durable Slack delivery (FR-006, FR-007, FR-009).** Persist or recover per-transition notices alongside milestone/correction state. A notice's retry uses its own count and due time in scheduled processing, including when a run is already `READY`. A readiness retry must observe the current PR/check/milestone conditions, not rerun implementation. Notify the original requester of withdrawal and renewed readiness for the same PR. Preserve existing blocker notices and issue retries.
4. **Remove runner and verify the deployment (FR-003).** Remove `SpecRunnerTag`, Fargate task/roles/logs, runner network/API and `ServeSpecRunnerFunction`, broker secret and runner-only artifact storage/policy, runner packaging and grants including ECS launch/pass-role. Retain the table, ingress identity, shared GitHub App, scheduled wake-up and existing policy controls. Audit the rendered template and deployment docs for stale requirements. Verify all [quickstart](quickstart.md) scenarios; stage enablement only after evidence is recorded.

**Design outputs**: [Data model](data-model.md), [Slack/GitHub and internal wake-up contract](contracts/direct-implementation.md), [Validation quickstart](quickstart.md).

## Complexity Tracking

No constitutional exceptions. The execution boundary and notice journal are required by FR-008 and FR-007 respectively; neither requires a new runner or persistence service in the initial design.
