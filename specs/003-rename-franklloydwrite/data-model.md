# Data Model: FrankLloydWrite Rename

This feature changes existing metadata and deployment configuration. It introduces no application schema, storage layer, record migration or new installation.

| Entity | Fields / relationships | Validation and transition |
|---|---|---|
| Agent identity | Display label, normalized base slug, persona self-name, canonical GitHub repository | Current user-visible name and self-name become `FrankLloydWrite`; normalized base becomes `agent-franklloydwrite`; links use the already-renamed `ServerlessOpsIO/agent-franklloydwrite`. Historical records and actual model/SDK references stay intact. |
| Backstage Component | Entity key, title, system reference, repository slug/link, TechDocs reference; existing type/lifecycle/owner | Old current key gives way to `component:default/agent-franklloydwrite`; title matches the display label; Component → `system:default/engineering-agents` → `domain:default/platform`. Exactly one current component after reconciliation. Spec 003 points to the new key; spec 001/002 relationship fields stay unchanged. |
| Slack installation | Workspace, app ID, bot identity, installed scope set, event subscriptions, app/bot labels, event URL | Same installation, bot identity, scopes, access and event types. Change labels and URL in place; endpoint ready → same app updated → Slack verifies URL → existing user receives a reply carrying the new identity. |
| GitHub app and installation | Stable app ID, installation IDs and owners, role qualifier, display label, project URLs, granted permissions, repository-selection mode and selected repositories | Discover all apps, then rename in place. Primary has no qualifier; supporting labels retain their existing qualifiers. Baseline and final stable IDs, roles, grants and repository access match. A service-generated slug may change; it is not evidence of replacement. |
| AWS deployment | Designated account/region, stack name, branch, HTTPS hostname/path and classification parameters/tags | Main resolves to `agent-franklloydwrite-main`; configured and serving host agree with Slack. Existing DNS zone suffix stays; account targeting and branch isolation are unchanged. Confirm stack and route before Slack cutover. |

Acceptance evidence is a before/after comparison using authorized consoles or read-only queries. Record identities, grants, links and outcomes, not tokens, app private keys, signing secrets or raw secret-bearing payloads. See the [surface contract](contracts/identity-surfaces.md) for required observations.
