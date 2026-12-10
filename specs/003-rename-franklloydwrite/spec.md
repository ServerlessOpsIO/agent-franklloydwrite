# Feature Specification: Rename Agent to FrankLloydWrite

**Feature Branch**: `feature/003-rename-franklloydwrite`

**Created**: 2026-12-10

**Status**: Draft

**Input**: The repository and deployment account have already been updated, but the old agent identity still appears elsewhere. Rename the agent to `FrankLloydWrite`, set its domain to `platform` and its system to `engineering-agents`, and verify the result in GitHub documentation, Backstage, Slack, and GitHub apps.

## Clarifications

### Session 2026-09-04

- Q: If the deployed Slack event hostname or CloudFormation stack name still contains the old agent name, must it be renamed for this feature to pass? → A: Rename both the Slack events hostname and the CloudFormation stack name. The old deployed instance was deleted and was in a different account from the new deployment.

### Session 2026-09-12

- Q: Should earlier specifications in Backstage still link to the agent after its catalog name changes? → A: Leave their catalog relationships unchanged as historical links, even if they no longer resolve.

### Adopted decision — GitHub app verification

- Q: Should GitHub acceptance require a new action by each agent app to show FrankLloydWrite with the appropriate role qualifier, or is checking the app listings enough? → A: Verify GitHub app listings, project links, roles, permissions, and repository access without generating new activity.

### Adopted decision — Fresh deployment and app installations

- Tom will delete the existing Slack and GitHub apps. FrankLloydWrite will be deployed as a new agent with new app registrations and installations. The replacement apps must carry forward the existing roles, permissions, and access; retaining the old app or installation IDs is not required.

### Adopted decision — Supporting app qualifier

- The tracked supporting GitHub app is named `FrankLloydWrite Builder`. Its qualifier changes from `Implementer` to `Builder`; its role, permissions, and access do not. Any other supporting app keeps its existing qualifier.

### Adopted decision — Events hostname

- The agent's hostname is `franklloydwrite.agents.platform.serverlessops.io`, so Slack's events go to `https://franklloydwrite.agents.platform.serverlessops.io/slack/events`. This replaces the earlier plan to keep the `sandbox.serverlessops.io` suffix. The path stays `/slack/events`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Recognize the agent in documentation and the catalog (Priority: P1)

As an engineering user, I want the documentation and software catalog to identify FrankLloydWrite consistently so I can find the right agent and understand where it belongs.

**Why this priority**: The repository rename is already complete; stale documentation and catalog entries make it look as if the old agent is still current.

**Independent Test**: Open the current README and handbook on GitHub, then independently find the agent in Backstage and verify its name and classification.

**Acceptance Scenarios**:

1. **Given** the current GitHub documentation, **When** a user reads the README or handbook and follows the agent's project links, **Then** the documentation calls the agent `FrankLloydWrite` and the links reach the renamed repository without relying on redirects from its old name.
2. **Given** the published Backstage catalog, **When** a user looks up the agent, **Then** they find one current component for `FrankLloydWrite`, classified under domain `platform` and system `engineering-agents`, with working links to the current repository and documentation.

### User Story 2 - Recognize the agent in Slack (Priority: P1)

As a Slack user, I want to find and interact with FrankLloydWrite in the new Slack installation so I can recognize the agent and continue using it with the access I already had.

**Why this priority**: Slack is a direct entry point for users; changing the documentation alone would leave the old identity visible in daily use.

**Independent Test**: Open the installed Slack app, check its app and bot display names, and exchange a message that asks the agent to identify itself.

**Acceptance Scenarios**:

1. **Given** the new Slack installation, **When** a user opens the app listing or views a new bot message, **Then** the app and bot are both shown as `FrankLloydWrite`.
2. **Given** a user who had access before the rename, **When** the user messages the new Slack app and asks its name, **Then** the agent replies as `FrankLloydWrite` without requiring broader permissions.

### User Story 3 - Recognize the agent's GitHub apps (Priority: P1)

As a GitHub workspace member, I want to recognize the agent and its supporting apps under the FrankLloydWrite name while still being able to tell their roles apart.

**Why this priority**: Users check app identities when reviewing repository access and app activity.

**Independent Test**: Inspect the agent-related GitHub app listings and project links. Verify display names and compare roles, permissions, and repository access with the pre-rename installations without generating new GitHub activity.

**Acceptance Scenarios**:

1. **Given** the replacement agent-related GitHub app installations, **When** a workspace member opens their listings and checks any project links, **Then** the primary app is shown as `FrankLloydWrite`, every supporting app uses the new name with its role qualifier (for example, `FrankLloydWrite Builder`), no agent app remains listed under the old name, and project links go directly to the renamed repository.
2. **Given** the pre-rename app access and roles, **When** a workspace member compares the new installations against that baseline, **Then** they find the same roles, permissions, and repository access.

### Edge Cases

- A match for `TESTr-Claude`, `agent-test-claude`, `agent-testr-claude`, or a case or format variant counts when it refers to this agent. A reference to Claude as the underlying model or SDK does not count.
- When the service requires a normalized identifier rather than a display label, the identifier represents the new name in the service's accepted format; users still see `FrankLloydWrite` as the agent name where display names are supported.
- An old repository link that still works via redirect fails the current-link check. A stale listing after publishing also fails acceptance until users see the new identity.
- Historical messages, commits, and records explicitly describing the former identity are not rewritten. Backstage relationships from earlier specification entries are historical and are not subject to current-link checks, even if they no longer resolve. Other material that still presents the former name as the current identity is in scope.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: All active references to this agent's former identity MUST use `FrankLloydWrite` or its surface-appropriate identifier. This applies across maintained repository content and active service surfaces, including identity-bearing documentation, configuration, examples, and test expectations. References to the project MUST point directly to the already-renamed repository.
- **FR-002**: Backstage MUST show a single current component for `FrankLloydWrite`, with system `engineering-agents` and domain `platform`, and working links to the renamed repository and the agent's documentation. Catalog relationships from earlier specification entries to the former component MUST remain unchanged; these historical links may no longer resolve.
- **FR-003**: The new Slack installation MUST display `FrankLloydWrite` for both the app and its bot and respond as `FrankLloydWrite` when asked its name.
- **FR-004**: All replacement agent-related GitHub apps in the workspace MUST use the new agent name, retaining role qualifiers on supporting apps, and MUST refer directly to the renamed repository wherever they display a project link.
- **FR-005**: Deploy FrankLloydWrite with new Slack and GitHub app installations. The new apps MUST match the previous roles, permissions, and access. App and installation IDs need not match. The rollout MUST NOT repeat the completed repository rename or deployment-account change.
- **FR-006**: The new deployment MUST use the new agent identity in both the Slack events hostname and the CloudFormation stack name.

### Key Entities *(include if feature involves data)*

- **Agent identity**: The canonical display name `FrankLloydWrite` and corresponding identifiers used in current references.
- **Catalog component**: The discoverable entry for the agent, classified under `engineering-agents` in `platform` and associated with the current repository and documentation.
- **App installations**: The new Slack app and bot and the replacement GitHub apps that represent the agent and its supporting roles.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: All four requested checks pass: current GitHub documentation, Backstage software catalog, installed Slack apps, and installed GitHub apps.
- **SC-002**: Review finds zero references that present the former name as the agent's current identity across maintained repository content and active agent surfaces, and zero current project links that rely on old-name redirects.
- **SC-003**: Catalog review finds exactly one current entry for the agent, with the requested domain and system and working project and documentation links.
- **SC-004**: A previously authorized Slack user receives a reply from the new app identifying the agent as `FrankLloydWrite`, and comparison against the pre-deletion baseline shows no changes to roles, permissions, or access. New app and installation IDs are expected.
- **SC-005**: The configured Slack events hostname and the deployed CloudFormation stack name both use the new agent identifier.

## Assumptions

- No new dependencies. Verification uses the existing repository, the designated deployment account, the catalog, and new installations in the existing Slack and GitHub workspaces. The old deployed instance in the previous account has been deleted.
- This is a rename and catalog classification change, not a change to agent capabilities. Existing role qualifiers distinguish supporting apps from the primary agent.
- Current references include identity-bearing examples and test expectations; historical records and unrelated uses of the old strings are not renamed.
