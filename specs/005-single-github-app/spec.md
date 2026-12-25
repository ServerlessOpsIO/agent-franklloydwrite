# Feature Specification: Single GitHub App

**Feature Branch**: `feature/005-single-github-app`

**Created**: 2026-12-25

**Status**: Draft

**Input**: The agent owner wants to use one existing GitHub App for both basic GitHub interactions and spec implementation. Remove the separate implementation App credentials and run the same checks against the shared credentials.

## Clarifications

### Session 2026-12-25

- Q: What should happen to spec implementation runs that are still open when the deployment switches from the old implementation App to the shared App? → A: No cutover handling is needed for existing implementation runs because the separate implementation App was never set up.
- Q: After consolidation, should each GitHub workflow keep its current token permissions, or should both workflows receive the combined permissions of the shared App? → A: Keep each workflow’s existing token permission limits, including any narrower read-only access it already uses.
- Q: Should this change update the repository’s GitHub App registration files, or only document how to configure an App that already exists? → A: Retain one supported registration manifest that requests the permissions for both workflows by default.
- Q: What live staging checks should be required to accept the single GitHub App change? → A: Run one basic GitHub interaction and one authorized spec implementation request through its ready-for-review notice with the shared App. Cover failure and correction paths with automated regression tests. Existing rollout prerequisites stay in place.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Configure one GitHub App for the agent (Priority: P1)

As the agent owner, I want to configure one GitHub App so the agent can perform its usual GitHub interactions and carry out authorized spec implementation without a second App or credential pair.

**Why this priority**: It removes a deployment dependency without taking away either GitHub workflow.

**Independent Test**: In staging, configure only the shared App credentials, install the App on an approved test repository with the access needed for both workflows, and fulfill the existing rollout prerequisites. Run one basic GitHub interaction and one authorized spec implementation request through its ready-for-review notice, and verify that both use the same App. Cover failure and correction paths with automated regression tests.

**Acceptance Scenarios**:

1. **Given** a deployment with only the shared App credentials and the existing prerequisites met, **when** the agent interacts with GitHub for basic tasks and for authorized spec implementation, **then** both workflows complete their expected GitHub actions as the same App without needing a second credential pair.
2. **Given** the shared-App deployment configuration, **when** the owner reviews the updated deployment inputs and operator guidance, **then** only the shared credential pair is offered and documented for both workflows, neither retired input is required or supported, and one supported GitHub App registration manifest requests the permissions for both workflows by default.
3. **Given** the previous checks for the implementation App credentials, **when** the equivalent checks run against the shared credentials, **then** the cases that previously passed still pass and the cases that previously failed still fail, including a missing client ID and a missing private key tested separately.
4. **Given** complete shared credentials, **when** spec implementation is disabled, another prerequisite is missing, or a request falls outside existing authorization or repository limits, **then** spec implementation stays unavailable or the request is refused as before.
5. **Given** an otherwise eligible request, **when** GitHub denies a required action because the App lacks installation or permission on the target repository, **then** the workflow handles the denial as before without switching Apps or relaxing access rules.
6. **Given** an authorized run reaches the work runner, **when** the runner's available credentials are inspected, **then** no GitHub App credentials are available to it.

### Edge Cases

- If either shared credential is missing, spec implementation remains unavailable even if the other credential and all non-credential prerequisites are present. There is no fallback to the retired credentials.
- If both shared credentials are present but the App is not installed on the target repository or lacks required access, the affected action fails under the workflow's existing error handling. The agent does not switch Apps or treat the failure as authorization to proceed.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The deployment MUST expose only `GitHubAppClientId` and `GitHubAppPrivateKey` as GitHub App credential inputs and MUST remove `SpecImplementationAppClientId` and `SpecImplementationAppPrivateKey` from the deployment template and active operator guidance.
- **FR-002**: Basic GitHub interactions and every operation that formerly used the implementation App MUST use the App identified by the shared credential pair, with no fallback to a separate App. Each workflow MUST retain its existing token permission limits, including any narrower read-only access it already uses.
- **FR-003**: Every existing check of the former implementation App client ID and private key MUST be run against the corresponding shared input with the same expected outcome. A missing shared client ID or private key MUST prevent spec implementation from enabling, and the shared private key MUST retain its existing secret protection.
- **FR-004**: Sharing the App MUST NOT change the default-off behavior, non-credential prerequisites, requester authorization, or repository limits of spec implementation, and MUST NOT grant the runner access to GitHub App credentials.
- **FR-005**: If GitHub denies an action because the shared App is not installed on the target repository or lacks permission, the affected workflow MUST handle the denial as before, without using another App or relaxing access rules.
- **FR-006**: The repository MUST retain one supported GitHub App registration manifest, which requests the permissions for both workflows by default. The manifest's requested permissions do not change the workflow token limits in FR-002.

### Key Entities

- **Shared GitHub App**: The existing App used by the agent for basic GitHub interactions and authorized spec implementation.
- **Shared credential pair**: The client ID and confidential private key for that App, supplied once per deployment.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The owner configures exactly one App and one credential pair for both workflows, down from two, with zero separate implementation App credentials to supply.
- **SC-002**: All existing implementation App credential checks pass when run against the shared credentials, with no loss of coverage for missing credentials or protection of the private key.
- **SC-003**: In live staging on an approved test repository, one basic GitHub interaction and one authorized spec implementation request complete using the same App, with the implementation request reaching its ready-for-review notice. Automated regression tests cover failure and correction paths, and no previously disallowed request in the regression checks becomes allowed. Existing rollout prerequisites still apply.

## Assumptions

- The replacement App already exists. For each enabled workflow, the owner installs it on the intended repositories with the access already required by that workflow; this change does not introduce new actions or relax existing safeguards.
- The separate implementation App was never set up, so there are no existing implementation runs that need cutover handling. Deployments stop supplying the retired inputs; a compatibility alias, automated migration, and retirement of an App in GitHub are out of scope.
- The change is limited to App consolidation; existing GitHub workflows and their non-credential behavior are otherwise unchanged.
