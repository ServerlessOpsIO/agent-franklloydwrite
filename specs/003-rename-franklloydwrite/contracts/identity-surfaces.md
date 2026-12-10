# External Contract: Agent Identity Surfaces

This is a metadata and behavior contract, not a new API. [Data model](../data-model.md) describes identity and access invariants; [quickstart](../quickstart.md) describes how to verify them.

**Canonical project root:** `https://github.com/ServerlessOpsIO/agent-franklloydwrite`.

| Surface | Expected observation | Must not change |
|---|---|---|
| GitHub README and handbook (FR-001) | Current agent is `FrankLloydWrite`. Project links start at the canonical root or a canonical subpath, not the former repository URL even if it redirects. | Real Claude model/SDK references and expressly historical records. |
| Backstage (FR-002) | One current component with title `FrankLloydWrite`, normalized key and resolved System → Domain chain from the data model. Repository and published TechDocs open directly on the current project/entity. | Historical relationships from spec 001/002, including those no longer resolving. |
| Slack (FR-003, FR-005) | The new installation uses a new app and installation ID. The installed app and bot both display `FrankLloydWrite`. An existing user can ask “What is your name?” and get a reply identifying the agent as `FrankLloydWrite`. | Roles, permissions (including scopes), user access, and event subscriptions match the pre-deletion baseline. Existing request/response behavior stays the same. |
| GitHub app listings (FR-004, FR-005) | New app and installation IDs are expected. Primary `FrankLloydWrite`, tracked supporting app `FrankLloydWrite Builder` (its qualifier was `Implementer` before the rename), and every other supporting app `FrankLloydWrite <existing role qualifier>`. Any project link uses the canonical root or subpath. No current listing under the old name. | Roles, permissions, and repository access match the pre-deletion baseline. No new activity as any agent app for acceptance. |
| Deployment and event entry point (FR-006) | CloudFormation in the designated account shows `agent-franklloydwrite-main`; installed Slack event subscription uses `https://franklloydwrite.agents.platform.serverlessops.io/slack/events`. Slack accepts the HTTPS endpoint verification and successfully delivers the message test. | AWS account, Slack signing/authentication and event schema; the path stays `/slack/events`. |

A stale user-facing listing, a redirect from an old project link, an unverified Slack event URL, or inability to compare the new installations’ roles, permissions, and access against the pre-deletion baseline blocks acceptance. A manifest diff or workflow success alone does not prove the live contract.
