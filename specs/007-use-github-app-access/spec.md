# Feature Specification: Use GitHub App Access

**Feature Branch**: `feature/007-use-github-app-access`

**Created**: 2026-12-25

**Status**: Draft

**Input**: Let anyone in the connected Slack workspace ask agent-franklloydwrite to implement a spec in any repository the GitHub App can work in, without maintaining separate lists of repositories or requesters.

## Clarifications

### Session 2027-01-08

- Q: Does a queued request count as work started? → A: Yes. A queued request counts as work started.
- Q: Does the ability to start work from Slack by itself authorize someone to direct GitHub PR corrections? → A: No. Slack access alone does not grant that authority.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Start work and see the result (Priority: P1)

As an engineer in the Slack workspace, I want to hand the agent a GitHub issue and see that work has started and that a pull request is available when it succeeds, without asking an operator to register me or the repository first.

**Why this priority**: Removing two separate approval lists makes eligible work easier to start and lets the team manage repository access in one place.

**Independent Test**: With the workflow enabled and neither legacy list configured, use a workspace member with no requester registration to submit an eligible issue in a repository that was not previously listed and for which the App has the necessary permissions. Verify both start messages and the resulting pull request.

**Acceptance Scenarios**:

1. **Given** the workflow is enabled, the App can work in the target repository, and the issue passes the existing eligibility checks, **when** any member of the connected Slack workspace submits a supported request, **then** the agent proceeds without a separate requester or repository approval, even if the requester has no linked GitHub account.
2. **Given** an eligible request, **when** the agent queues it, **then** the requester sees a message in the originating Slack conversation and the related GitHub issue has an agent comment indicating work has started. Both messages may describe the request as queued.
3. **Given** a fresh run completes successfully under the existing workflow rules, **when** the requester looks in the target repository, **then** one open pull request from the agent contains the resulting changes for the issue. The agent does not merge it.
4. **Given** the deployment template, **when** an operator looks for a list of requesters or repositories to configure, **then** there is none: `SpecImplementationPrincipals` and `SpecImplementationRepositories` have been removed.

---

### User Story 2 - Keep existing safeguards in effect (Priority: P2)

As a repository owner, I want the agent to stop when it lacks access or fails an existing safeguard, so removing the two lists does not grant additional GitHub permissions or bypass checks on the work.

**Why this priority**: Broadening who can ask must not broaden what the App can do or remove safeguards on implementation and publication.

**Independent Test**: Submit otherwise valid requests against a repository the App cannot access, one where the App lacks a required permission, and one where an existing Plan check prevents work. Confirm that the agent does not bypass any of these boundaries.

**Acceptance Scenarios**:

1. **Given** the App cannot access the target repository, **when** a Slack member requests work there, **then** the agent does not start or publish work and tells the requester it could not proceed, without confirming whether an inaccessible issue exists.
2. **Given** the App can access the repository but lacks a permission required for a step, **when** that step is needed, **then** the agent reports the blocker without retrying with broader access or claiming completion. If the required start comment cannot be confirmed, implementation does not begin.
3. **Given** a message fails an existing request, Plan, confirmation, safety, or publication check, or the workflow is disabled, **when** it reaches the relevant check, **then** the existing behavior still applies. For example, a spec path alone does not start work, and a proposed change to a protected path is not published.
4. **Given** an existing run requires explicit confirmation from the original Slack requester, **when** a different workspace member attempts to confirm it, **then** that confirmation is not accepted.
5. **Given** a new run has no verified GitHub requester identity, **when** a GitHub user otherwise ineligible to direct corrections claims to be the Slack requester, **then** the agent does not act on that claim. GitHub users who qualify under existing repository-role or reviewer rules can still direct corrections under the same conditions as before.
6. **Given** a message does not pass the existing Slack message verification or workspace checks, **when** it purports to request implementation, **then** the agent does not start work.

### Edge Cases

- If the App loses access mid-run, the agent stops at the blocked step, reports it without claiming completion, and does not use another credential to finish. Earlier changes already published are not undone by this feature.
- A repeat request for the same work follows the existing duplicate and resume rules; it does not create a second pull request just because the member can now trigger the agent.
- If a message names no issue or multiple issues, the existing request guidance applies; wider eligibility does not change how the agent selects the issue.
- If GitHub rejects or cannot confirm the required start comment, the agent follows existing blocker handling without telling Slack that implementation has started.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: When spec implementation is enabled, the agent MUST accept supported Slack implementation requests from any member of the connected workspace without separately approving the requester or requiring a linked GitHub identity. `SpecImplementationPrincipals` MUST NOT be used. Existing Slack message verification and workspace boundaries MUST remain in place.
- **FR-002**: The GitHub App's installation and granted permissions MUST determine repository access for implementation. `SpecImplementationRepositories` MUST NOT be used to enable the workflow or to decide which repositories are eligible. Both legacy settings MUST be removed from the deployment template.
- **FR-003**: If the App cannot access the target or perform a required step, the agent MUST stop at the blocker and report it to the requester without claiming successful completion or substituting another credential or broader access. A failure to open an inaccessible issue MUST NOT disclose whether that issue exists.
- **FR-004**: The agent MUST retain all other existing checks, including workflow enablement, issue selection, Plan validation and confirmation, original-requester confirmation for existing runs, duplicate and resume handling, execution isolation, protected paths and branches, authorization of GitHub review corrections, and readiness checks. A Slack request alone MUST NOT establish the requester's GitHub identity or grant GitHub review authority.
- **FR-005**: For an eligible request, queueing counts as work started. The agent MUST signal that milestone in the originating Slack conversation and on the referenced GitHub issue. The agent MUST continue to confirm the required issue comment before beginning implementation. Once that comment is confirmed, uncertain delivery of the Slack start notice or exhaustion of its retries MUST NOT block implementation or normal completion. The agent MUST NOT claim the notice was delivered without confirmation. A run can succeed without satisfying SC-002, which still requires both start messages to be observed.
- **FR-006**: On a fresh run that completes successfully, the agent MUST leave one open implementation pull request in the target repository for the requested issue, without merging it or bypassing existing publication and readiness rules.

### Key Entities *(include if feature involves data)*

- **Slack implementation request**: A workspace member's request in a Slack conversation that identifies one GitHub issue.
- **Target repository and GitHub App installation**: The repository that owns the issue, and the App installation and permissions that govern the agent's operations there.
- **Implementation run**: The work associated with the issue, its originating Slack conversation, its progress updates, and its resulting pull request.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In an end-to-end test with neither legacy list configured, one previously unregistered workspace member successfully starts work in one previously unlisted repository to which the App has the required access, without operator intervention after submission.
- **SC-002**: In every successful fresh-run acceptance test, the requester can find both start messages (one in the requesting conversation and one on the related issue) and one open, unmerged pull request from the agent by successful conclusion, without submitting the request again.
- **SC-003**: Across tests for absent App access, missing required permissions, and other existing checks that block work, zero blocked operations succeed through a fallback or bypass and zero blocked runs are reported as complete.

## Assumptions

- “Any repository” means any repository on which the existing GitHub App is installed and has the permissions needed for the work. No changes to installations or permission grants are part of this feature. Operators should consider the connected workspace's membership when deciding where the App is installed with implementation permissions.
- Existing issue-based Slack request forms, workflow enablement, follow-up reporting, and review behavior remain in scope as compatibility constraints. Unrelated workflows, including document publishing, are unchanged.
- Queueing an eligible request counts as work started; merely receiving it does not. The existing Slack conversation is the destination for the start notice.
- For new requests without a verified GitHub requester identity, the requester-specific review exception cannot be established. Existing repository-role and reviewer eligibility rules still apply; no replacement Slack-to-GitHub mapping is introduced.
