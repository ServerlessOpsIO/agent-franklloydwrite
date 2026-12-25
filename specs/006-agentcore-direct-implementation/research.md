# Phase 0 research: AgentCore Direct Implementation

**Date**: 2026-12-25 · **Feature branch**: `feature/006-agentcore-direct-implementation`

Repository-based research used the merged [specification](spec.md), the current implementation sources and stack, and the compatibility contracts for features 002, 004 and 005. No live platform behavior was assumed or tested.

## R1 — Execution and scheduling

- **Decision:** Keep signed Slack admission and its short response separate from execution. Reuse the scheduled rule and reduce its Lambda to a bounded wake-up caller of the existing AgentCore Runtime. AgentCore claims due records and executes, publishes, watches, and reports; the wake-up carries no repository, work text, or consent. Gate the internal route separately from conversation ingress, with scoped IAM invocation and a short-lived service assertion bound to the internal purpose and invocation context, using established authentication primitives. Replays are harmless wake-ups, and the durable lease still governs mutations.
- **Rationale:** `src/agent/implementation.py` already admits work separately from `src/handlers/FollowSpecImplementation/function.py`. `src/common/common/slack/agentcore.py` has a 100-second conversation attempt budget; acceptance must not wait for a skill or CI. Scheduled reconciliation already advances work after the Slack turn ends.
- **Alternatives considered:** Execute inline in the Slack request (couples work to reply and retries); keep Lambda as repository executor or retain Fargate fallback (violates direct execution); introduce a new event-driven orchestration stack (unneeded for the current workflow).

## R2 — Runtime command boundary

- **Decision:** Run the repository's exact `/specify-implement` command in a per-attempt isolated execution context within the AgentCore Runtime deployment. Separate trusted model access, GitHub/Slack writes and AWS state access from repository commands and descendants. Enforce a dedicated workspace and home, no inherited secret-bearing environment, files, descriptors or broker sockets, no access to other processes' secrets or cloud credential sources, and no path to privileged local endpoints. General outbound access is allowed. If model mediation is needed, keep credentials in the trusted plane and expose only a narrowly scoped, bounded model interface, not a generic privileged proxy. Isolation applies to implementation and both correction modes.
- **Rationale:** The Linux arm64 agent image carries a Claude Agent SDK executable and runs as a non-root user (`src/agent/Dockerfile`), but that is not evidence of isolation from another process running in the same runtime. A clean environment, a temporary directory and SDK tool instructions alone do not meet FR-008.
- **Alternatives considered:** A plain subprocess with filtered environment (insufficient); carry over ECS isolation (a separate runner); an egress service allowlist (not required). The in-runtime enforcement mechanism remains unselected until manual tests demonstrate it.

## R3 — GitHub, state and replay

- **Decision:** Preserve the existing admission and one-app permissions. Keep DynamoDB run records, due times, leases, checkpoint validation and the remote-write journal. Replace the runner protocol with a local result interface; reuse the evidence and publication rules from `src/common/common/spec_implementation/`. Reconstruct work from the confirmed published head plus durable task evidence; keep only bounded attempt-local checkout and proposal data in the first design. Reconcile ambiguous writes before advancing. A stale attempt cannot publish or continue after losing its claim.
- **Rationale:** Task-group ordering, explicit resume, and one owned PR are consistency properties of the workflow, not of Fargate. `delivery.py` already distinguishes publishing completion from PR readiness and reconciles writes on resume. The confirmed GitHub state, not an unverified local checkout, governs progress.
- **Alternatives considered:** Store the whole workspace durably (larger scope and retention exposure); treat the local workspace or AgentCore session as the only source of truth (not durable); publish a single final diff (loses task-based delivery). Whether real skill execution can resume at these boundaries is an open runtime probe, not a proven property.

## R4 — Slack delivery and correction transitions

- **Decision:** Use a persisted, per-transition notice ledger and a single-attempt Slack send adapter with automatic transport retries disabled for these notices. Classify accepted, proven not delivered and uncertain separately. Default to two automatic retries after the first attempt, with backoff and any Slack retry-after honored; only proof of non-delivery permits another attempt. A timeout, lost response, interrupted write or “not found” from a partial history search is not proof. Re-evaluate completion eligibility immediately before a ready send or retry. Persist withdrawal when a published authorized correction invalidates a head with confirmed GitHub readiness, regardless of Slack delivery; supersede the obsolete ready notice and renew readiness only after gates hold on the new head.
- **Rationale:** `src/common/common/slack/api.py` returns a boolean after retrying exceptions; it cannot tell whether Slack accepted an earlier send. `watch.py` records issue readiness and returns early for an already-ready head, so a separate delivery continuation must be durable even when the issue milestone is already confirmed. The general-purpose Slack helper need not change other workflows.
- **Alternatives considered:** Blind resend on any error (can duplicate); only notify once (fails confirmed non-delivery retry); rely on Slack history absence or assume a client token guarantees deduplication (not established).

## R5 — Removal and verification

- **Decision:** Remove the runner image/package, Fargate resources, runner network/endpoints, broker routes and secrets, runner-specific artifact bucket/access, configuration and documentation. Keep feature enablement, approved repositories, signed ingress, mapped principals, protected paths, GitHub App and scheduled follow-up. Keep unrelated publishing and conversations unchanged. No legacy-job drain, migration or fallback. Replace runner-facing unit tests with direct execution seam tests and preserve existing behavioral regressions.
- **Rationale:** `template.yaml` currently couples `SpecRunnerTag` to enablement and provisions runner resources from that condition. `tests/unit/spec_implementation/` already covers the workflows that must survive the transport change.
- **Alternatives considered:** Keep disabled runner infrastructure for old jobs (explicitly unnecessary); remove scheduled follow-up with the runner (breaks checks, corrections and notices).

## Runtime prerequisites — open pending manual testing

| ID | Manual verification needed | Decision held open |
|---|---|---|
| RT-1 | Prove isolation in deployed AgentCore with harmless stand-ins for secrets and unrelated workspaces, including child processes, credential sources and privileged local services; verify ordinary test egress. | Supported isolation mechanism and any necessary runtime capabilities. |
| RT-2 | Invoke the fixture's real `/specify-implement` skill on arm64, with tools, approved model access, checkpoint exchange and all three execution modes. | Exact packages, versions, model mediation and image changes. |
| RT-3 | Measure scheduled invocation, runtime/idle lifetime, timeouts, storage and concurrency bounds; interrupt work before and after a confirmed checkpoint. Verify fencing, cleanup and automatic reconciliation on expired-lease takeover, with no restart until explicit, authorized resume. Verify resume from confirmed progress using a representative multi-task spec. | Safe invocation, lease, checkpoint and cleanup limits; whether additional bounded checkpoint persistence is required. |
| RT-4 | In Slack-connected staging verify scoped runtime IAM, state and GitHub/Slack access, then exercise or inject known rejection and ambiguous Slack outcomes at the send boundary. | Exact role and transport configuration and any supported positive delivery reconciliation. |

These are deployment-evidence gates, not questions for the owner. No new runtime dependency is confirmed. If a needed capability cannot be demonstrated, stop at the affected step, report the blocker, and keep direct implementation disabled for rollout. Do not fall back to a runner, run unisolated commands, broaden GitHub permissions, or claim readiness without evidence.
