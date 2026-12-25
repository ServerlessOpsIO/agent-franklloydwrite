# Contract: Slack issue request through AgentCore delivery

This contract changes execution ownership and readiness notification, not admissible work. Use the [issue request contract](../../004-github-issue-link-handling/contracts/slack-work-request.md) for input and [existing implementation contract](../../002-speckit-implementation/contracts/sdd-implement.md) for unchanged Plan, resume, GitHub milestone, check and review rules. If an older contract describes path-only requests, a separate App or a runner, use features 004, 005 and 006 respectively for those surfaces.

## Slack entry and requester feedback

- A signed authorized Slack user sends `Please work on <issue>` or `sdd-implement <issue>` using exactly one supported GitHub issue URL or `owner/repo#number`. Resolve only the issue in the verified message, never attachment/history or a spec path. A path alone prompts for an issue; multiple issues prompt for disambiguation without a lookup. Use existing refusals, approved repository gating, Plan proof and explicit override/resume sentences. No work is started from an unsigned or unauthorized request or a stale/foreign confirmation.
- The conversation turn returns the existing accepted/confirmation/refusal response without waiting for work or checks. A blocked workflow reports step and reason to the original conversation when available; an open PR link in a blocker does not imply readiness. Do not report completion for pending, failing or unobservable required checks, unconfirmed required issue milestones, or a closed/diverged PR. Preserve existing pause, blocker, milestone retry and explicit-resume rules.

## GitHub delivery

| Observable event | Contract |
|---|---|
| Implementation starts | Only after admission, owned branch preparation and confirmed start milestone. AgentCore invokes the target repository command; there is no fallback. |
| Accepted task group | Confirm one guarded commit per group on the existing implementation branch before acknowledging it and advancing. Keep existing protections and use the shared App with repository-scoped permissions. |
| Implementation published | Open one new PR for a fresh request after task validation and completed publication. Reconcile uncertain remote mutations and follow the same owned PR on explicit resume. The workflow never merges. |
| Ready for review | Confirm published head, open owned PR and all required checks passing (or verified none). Confirm preceding milestones and post/confirm the originating issue's ready update linking the same PR. Only then is a Slack ready notice eligible. |
| Authorized review correction published | Withdraw readiness for the previous head, update the issue via its existing milestone flow, and notify the original requester in Slack that this same PR is not currently ready. Verify the correction's head again and confirm issue milestones before a distinct Slack ready-again notice. A correction requester does not replace the original Slack recipient. |

## Slack notice delivery semantics

- Destination: original verified Slack conversation/thread, not a new channel or the GitHub review author. Ready text identifies the work, links the implementation PR and says ready for review, not merged. Withdrawal links that PR and says readiness is withdrawn pending verification of the correction.
- Each transition has a durable identity and an independent delivery status. For these notices a send makes exactly one post attempt at the transport boundary. Slack acceptance with a receipt confirms delivery; documented definitive rejection or a proven failure before submission means `confirmed_undelivered`; any ambiguous outcome means `uncertain`. Never infer non-delivery from timeout, a generic transport exception, or incomplete conversation history.
- Retry a still-current ready notice automatically on a later tick only if confirmed undelivered, with a bounded limit (planned default: two retries after the first attempt). Recheck readiness before a send or retry. The same safe delivery policy applies to the withdrawal notice. Attempt withdrawal first and let its bounded confirmed-undelivered retries settle before sending renewed readiness. Do not resend an uncertain withdrawal or send a late withdrawal after renewed readiness; unresolved Slack delivery does not change GitHub readiness. Reconcile uncertain receipts only when authoritative evidence is available. Retry never reimplements, reopens a PR, reposts a milestone, or rewrites a commit.

## Internal wake-up and deployment boundary

- The scheduler invokes the existing AgentCore Runtime on its own service-only path, with a distinct authenticated, short-lived wake-up envelope. It supplies no target, user text, result, or approval. Invalid wake-ups do not advance runs. The trusted runtime retrieves due records and uses the existing conditional lease/journal model; a duplicate wake-up is not a duplicate request. Keep wake-up responses to bounded status or outcome counts.
- The deployment requires no runner image, tag, service, broker, job token or runner-specific network/configuration. Existing implementation enablement, instance-level repository and principal configuration, path protections, shared GitHub App and Slack connection remain. The scheduler triggers work; it does not execute repository code.
- Repository commands receive one attempt workspace and a bounded task/correction scope, no agent credentials or access to unrelated workspaces; general outbound access is permitted. Only trusted AgentCore components may authenticate to GitHub, Slack, and durable state on behalf of a run. Missing platform capabilities produce a blocker and never authorize downgrading the boundary.
