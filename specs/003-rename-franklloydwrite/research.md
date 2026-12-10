# Research: Rename to FrankLloydWrite

Repository inspection only; no AWS, Backstage, Slack, or GitHub workspace state was checked. The live checks in the quickstart are implementation-time prerequisites and acceptance evidence.

> **Rollout superseded:** The staged Slack release and in-place app edits described in §§3–5 are historical research, not rollout instructions. Follow [the approved plan](plan.md) and [quickstart](quickstart.md): one implementation merge, a fresh AWS deployment, and new Slack and GitHub app installations with the same roles, permissions, and access as the pre-deletion baseline. Receiver readiness is required before Slack sign-off, not as a workflow pause. F1 remains open.

## 1. Canonical identity and search scope

- **Decision:** Use `FrankLloydWrite` for display and persona, `agent-franklloydwrite` for the project slug and normalized component/base infrastructure name, and `ServerlessOpsIO/agent-franklloydwrite` for the GitHub project root. Review legacy-name matches in context, including both old slugs, separator/case variants and old system labels that still classify the current agent.
- **Rationale:** `specs/003-rename-franklloydwrite/catalog-info.yaml` already references the renamed project; the root README, app manifests, persona, config and tests still contain old strings. Historical spec records and actual Claude SDK/model references are not current agent branding. A live maintainer link (for example, the issue reference in `src/common/common/spec_implementation/README.md`) should go directly to the renamed repository even when pointing to an old issue.
- **Alternatives considered:** A global replacement would rewrite history and risk changing SDK references; renaming only the README would leave live configuration and fixtures stale. A shared branding library would not remove the need to align external manifests and deployment config.

## 2. Backstage and TechDocs

- **Decision:** Rename the root Component key, set the display title, and point its `spec.system` to `system:default/engineering-agents`; verify the resulting System is in `domain:default/platform`. Keep type, lifecycle, namespace and owner. Update the current spec resource's system and component relationship; do not change spec 001/002 catalog relationships. Use the existing TechDocs publishing workflow and catalog refresh/retirement process.
- **Rationale:** Backstage classifies a Component into a domain through its System; a new Component-level `domain` field would not establish that relationship. `.github/workflows/techdocs-docs.yml` publishes by namespace/kind/name, so publishing and catalog reconciliation must target the new key. Old registrations or stale entities can leave a duplicate even when the YAML is correct. Confirm the existing System resolves to the expected Domain before publishing; an absent or misclassified organization entity needs its catalog owner, not a duplicate stub in this repository.
- **Alternatives considered:** Keeping the old component key and changing just its title would leave the old identifier current. Registering both keys as current aliases fails the single-entry requirement. Rewriting earlier spec links contradicts FR-002.

## 3. AWS deployment naming and Slack event cutover

- **Decision:** Use `agent-franklloydwrite-main` for the production stack and `agent-franklloydwrite.sandbox.serverlessops.io` for the Slack events hostname, retaining `/slack/events`. Align the SAM base name, parameter/tag classification (`platform` / `engineering-agents`), config, docs and tests. Keep branch suffixes and existing resource naming derivation. Verify Main's effective stack name rather than assuming SAM's local setting controls CI.
- **Rationale:** `docs/handbook/05-ci-cd.md` documents `<repository>-<branch slug>` via the SAM deploy action; `cfn-parameters.json` supplies the hostname and derives runtime names from the repository. `sandbox.serverlessops.io` is the existing DNS zone suffix, not the catalog domain. CloudFormation stack names are not editable in place: use the expected stack in the designated account, updating it if already present or deploying it via Main if absent. Preflight hostname/resource ownership before applying changes; do not assume that the deleted old-account stack proves the current account has no conflicts.
- **Alternatives considered:** A DNS alias for the old identity or retaining the old stack fails FR-006. Repeating the account move is out of scope. Updating live Slack and AWS simultaneously is unsafe: `Main` and `Slack app` run independently, so bring up DNS/TLS and the receiver first, then publish Slack changes. If a cutover fails, repair and reapply to the same installation; only restore a prior endpoint if confirmed working, and never recreate the deleted old-account stack.

## 4. Slack app identity

- **Decision:** Change app/bot labels in `apps/slack/manifest.yaml`, the event URL in `apps/slack/settings.json`, and self-identification in `src/agent/persona.md`. Apply to the recorded `SLACK_APP_ID` via `Slack app` after endpoint readiness, verify Slack's event URL challenge, then test a message from an existing user. Compare the installed permissions as well as the manifest; a successful workflow alone is insufficient.
- **Rationale:** The workflow reapplies the source definition on pushes and a schedule; a console-only label change would drift. Its permission check detects missing required scopes but does not replace a before/after comparison. Events are not delivered until Slack verifies the address.
- **Alternatives considered:** `create`, reinstalling, changing scopes or rotating credentials are not needed for an identity change and would violate or risk FR-005.

## 5. GitHub app identity and evidence

- **Decision:** Update both tracked manifests and have an authorized app owner edit each existing live app in place. Use `FrankLloydWrite` for primary, `FrankLloydWrite Implementer` for the tracked supporting app, and preserve existing role qualifiers for any additional apps found in the workspace. Compare stable IDs, roles, permissions and repository selections from read-only listings before and after.
- **Rationale:** `scripts/github_app_setup.py` creates a new app; modifying a manifest is not a live update. Two definitions are visible in `apps/github/`, but only a workspace inventory establishes the full set. Names and service-generated slugs are not stable identity keys. Check project links directly (including manifest URL fields); leave disabled webhook delivery disabled.
- **Alternatives considered:** Recreating apps risks installation and credential changes; generating a commit, PR, issue or other app activity to prove the rename is explicitly outside acceptance. No new integration or dependency is needed.
