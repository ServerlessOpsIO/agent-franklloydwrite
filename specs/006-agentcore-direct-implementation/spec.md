# Feature Specification: AgentCore Direct Implementation

**Feature Branch**: `feature/006-agentcore-direct-implementation`

**Created**: 2026-12-25

**Status**: Draft

**Input**: The agent owner wants the AgentCore instance to perform Spec Kit implementation itself, without dispatching to a separate runner, while still delivering a pull request, an issue update, and a Slack completion notice.

## Clarifications

### Session 2026-12-25

- Q: When AgentCore runs a repository's implementation commands directly, which limits from the separate runner must still apply? → A: Keep agent credentials and unrelated workspaces out of reach of repository implementation commands, but allow general outbound network access.

- Q: What should happen to unfinished implementation requests when the separate runner is removed? → A: No special cutover requirement for existing runner jobs; the agent is not in widespread use.

- Q: If the issue confirms that a pull request is ready but Slack does not confirm delivery, when should the agent try sending the completion notice again? → A: Retry automatically up to a set limit, only when the agent can confirm the notice was not delivered, without repeating implementation.

- Q: After an authorized review correction makes a pull request ready again, what follow-up should the original requester receive in Slack? → A: Notify the original requester in Slack both when readiness is withdrawn and when it is confirmed again.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Request implementation and receive work ready for review (Priority: P1)

As the agent owner, I want to ask the agent in Slack to implement a planned spec and receive the results without operating a separate workflow runner.

**Why this priority**: Removing the separate runner simplifies operation; keeping the same request and delivery flow lets the owner see what was done and review it.

**Independent Test**: In a Slack-connected test deployment with no spec runner installed, send one authorized request referencing a GitHub issue with a planned spec that is ready for implementation. Verify that the AgentCore instance performs the work, and that the Slack completion notice and the issue's completion update both point to the same new pull request containing the requested changes.

**Acceptance Scenarios**:

1. **Given** an authorized requester, an eligible issue identifying a planned spec, and no spec runner in the deployment, **when** the requester asks the agent in Slack to implement the spec, **then** the AgentCore instance performs the Spec Kit implementation phase without sending the work to a separate runner and opens a new pull request containing the completed work. The deployment works without provisioning or configuring a spec runner.
2. **Given** the requested changes are published, the pull request is open, and all required checks have passed or none apply, **when** the agent confirms readiness, **then** it posts a completion update linking the pull request on the related issue and sends the requester a Slack message linking the same pull request and saying the work is ready for review, not merged.
3. **Given** implementation stops because a required capability is unavailable or publishing fails, **when** the agent reports the blocker, **then** the requester sees in Slack which step stopped and why, with no success claim or dispatch to a fallback runner.
4. **Given** required checks are still pending, have failed, or cannot be verified, or the required issue updates cannot be confirmed, **when** the agent reports the state of the work, **then** it does not send a Slack completion notice. An already opened pull request does not by itself count as completion.
5. **Given** a request contains only a repository-spec path, is unauthorized, targets a repository outside the approved set, or has an unverified Plan and no permitted override, **when** the agent receives the request, **then** it does not start implementation and responds according to the existing request and authorization rules.

6. **Given** GitHub readiness for the pull request is confirmed, even if the initial Slack readiness notice is pending, failed, or uncertain, **when** a published authorized review correction withdraws readiness and readiness is later confirmed again, **then** the agent sends withdrawal and renewed readiness notices to the original requester for the same pull request. The agent supersedes obsolete ready notices and sends renewed readiness only after the existing completion conditions are met for the corrected head.

### Edge Cases

- A repeat request for a spec with an existing implementation branch or open pull request follows the existing explicit-resume rules; it does not automatically open another pull request. On expired-lease takeover after interrupted implementation, the agent automatically reconciles against confirmed checkpoints, then waits for explicit, authorized resume before restarting implementation.
- If the issue completion update is confirmed but the Slack notice is confirmed undelivered, the pull request and issue update remain in place, and the agent retries only the notice, up to the set limit. If delivery is uncertain, the agent does not treat the notice as delivered or retry it while its delivery status remains uncertain.
- If the agent cannot confirm a required issue update, it follows the existing milestone reporting and retry rules without treating the pull request as proof of completion.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The agent MUST continue to accept implementation requests in Slack through the existing GitHub issue reference flow. Changing where the work runs MUST NOT change requester authorization, approved repositories, how the issue and spec are selected, or Plan verification and explicit override rules.
- **FR-002**: The AgentCore instance MUST perform the Spec Kit implementation phase itself for accepted requests and MUST NOT dispatch that work to a separate runner, including as a fallback.
- **FR-003**: The separate spec runner MUST be removed. Deploying, configuring, and using Spec Kit implementation MUST NOT require a separate spec-runner deployment or runner-specific configuration. Runner removal has no special cutover requirement for jobs already running on the old runner.
- **FR-004**: For a fresh successful request, the agent MUST publish the completed changes and open one new pull request for the requested spec, following existing review and branch protections. It MUST NOT merge the pull request as part of implementation.
- **FR-005**: The agent MUST post a completion update on the issue used to request the work, linking the implementation pull request, only after the changes are published, the pull request is open, and required checks have passed or none apply.
- **FR-006**: The agent MUST send the requester a Slack completion update identifying the completed work, linking its pull request, and stating that it is ready for review. It MUST NOT send that notice until the existing completion conditions, including confirmation of required issue updates, are met.
- **FR-007**: When a blocker prevents a required step from succeeding, the agent MUST identify the blocked step and reason to the requester in Slack without claiming completion. A Slack delivery failure MUST NOT trigger reimplementation or duplicate repository work. After the issue completion update is confirmed, the agent MUST retry the Slack completion notice automatically up to a set retry limit, and only when it can confirm the notice was not delivered.

- **FR-008**: Repository implementation commands MUST NOT be able to access agent credentials or unrelated workspaces. These commands MAY have general outbound network access, without a restriction to explicitly approved services.

- **FR-009**: For an authorized review correction, the agent MUST notify the original requester in Slack when readiness for review is withdrawn and again when it is confirmed for the same pull request. Confirmed GitHub readiness, not initial Slack delivery, MUST determine whether a published authorized correction triggers withdrawal. The agent MUST stop sending or retrying obsolete ready notices. The renewed readiness notice MUST meet the completion conditions in FR-006 for the corrected head.

### Key Entities *(include if feature involves data)*

- **Implementation request**: The authorized Slack request that identifies one GitHub issue and its planned spec.
- **Related issue**: The issue from which the work is selected and on which progress and completion are recorded.
- **Implementation pull request**: The review record for the published changes, with required check results and a link shared in the completion updates.
- **Completion updates**: The issue comment and the Slack notice that identify the same implementation pull request and tell the requester that work is ready for review.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a test deployment with no separate runner configured or available, one eligible request goes from assignment to ready for review without the owner starting or operating any separate runner.
- **SC-002**: In every successful fresh-request acceptance test, the requester can find three matching results without resubmitting the request: one new pull request containing the requested changes, a completion update on the originating issue, and a completion notice in the requesting conversation. Both updates identify the same pull request as ready for review, not merged.
- **SC-003**: In all acceptance tests where a mandatory step is blocked, required checks are unresolved, or a required issue update is unconfirmed, there are zero false completion notices. When a blocker stops progress and messaging is available, the requester can identify which step stopped and why from the notice.
- **SC-004**: Across the no-issue, unauthorized-requester, unapproved-repository, and unverified-Plan-without-override test cases, zero implementations start.
- **SC-005**: In direct-execution isolation tests, repository implementation commands cannot read agent credentials or access unrelated workspaces. Those commands are not restricted to an approved list of outbound services.

## Assumptions

- “Message the agent with a spec” means asking it to implement the spec identified by a supported GitHub issue reference. Direct repository-spec requests remain unsupported in Slack (see [issue link handling](../004-github-issue-link-handling/spec.md)). A completion notice goes to the Slack conversation where the request was made.
- Existing implementation behavior remains in scope as a compatibility constraint, including task-based delivery, issue milestones, check follow-up, explicit resume, and authorized review corrections. This feature does not redesign them or broaden existing repository permissions or write protections. Unrelated workflows and document publishing are out of scope.
- No new AgentCore dependencies are known yet. Manual testing in a Slack-connected test deployment with an approved repository and a planned test spec will establish what capabilities are needed to run the implementation phase directly. Missing capabilities are blockers, not grounds to use the removed runner or bypass existing protections.
