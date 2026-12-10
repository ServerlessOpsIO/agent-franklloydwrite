# Implementation Plan: Rename Agent to FrankLloydWrite

**Branch**: `feature/003-rename-franklloydwrite` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: `specs/003-rename-franklloydwrite/spec.md`

## Summary

Update the agent's current identity in GitHub documentation, Backstage, Slack and GitHub app settings without replacing any installation, changing access, or repeating the repository or account move. Publish the catalog entry under `engineering-agents` in `platform`; deploy the renamed CloudFormation stack and Slack events hostname before switching the existing Slack installation to the new URL. Keep earlier spec catalog relationships historical. Use the existing delivery and publishing tools rather than introducing a new integration or changing agent capabilities.

## Technical Context

| Area | Plan |
|---|---|
| Language/version | Python 3.14; Markdown, YAML, JSON and TOML for identity sources and docs. |
| Primary dependencies | Existing Claude Agent SDK and Bedrock AgentCore runtime, AWS SAM/CloudFormation, GitHub Actions, Backstage/TechDocs, Slack manifest tooling and GitHub App manifests/settings. No additions. |
| Storage | Existing repository files and service-managed app/catalog metadata. No application schema or data migration. |
| Testing | Existing pytest suite, Slack manifest offline checks, SAM lint, contextual old-name audit and live surface checks against a pre-change baseline. |
| Target platform | GitHub repository and org, Backstage catalog, existing Slack installation, designated AWS deployment account (AgentCore, Lambda and HTTPS events endpoint). |
| Project type | Deployed conversational agent plus operational documentation and configuration. |
| Performance goals | No new performance targets or behavioral changes; existing Slack user must still get a reply after the cutover. |
| Constraints | Preserve installed identities, scopes, grants and repository access; no GitHub app activity for proof; no replacement app or account move; do not rewrite historical relationships. |
| Scale/scope | One agent, one current Backstage Component, one existing Slack installation for the workspace, two tracked GitHub app definitions plus all additional live agent apps identified at baseline, one renamed production stack and events hostname. |

## Constitution Check

*Gate evaluated before Phase 0 and again after Phase 1.*

- **Pre-research: pass (no ratified gates).** `.specify/memory/constitution.md` is an unfilled template with no ratified principles or governance. The applicable scope and access constraints come from the feature spec.
- **Post-design: pass.** The design preserves historical links and app access, adds no dependency or persistence changes, uses the existing deployment paths, and requires both offline and live verification. No constitution violations or exceptions to justify.

## Project Structure

### Documentation (this feature)

```text
specs/003-rename-franklloydwrite/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/identity-surfaces.md
└── quickstart.md
```

`tasks.md` belongs to the next Spec Kit step and is not generated here.

### Source and configuration (repository root)

```text
README.md, docs/index.md, docs/handbook/       # current docs and direct project links
catalog-info.yaml, specs/003-rename-franklloydwrite/catalog-info.yaml
apps/slack/{manifest.yaml,settings.json}        # labels, events URL
apps/github/{manifest.json,implementation-manifest.json}
src/agent/persona.md                            # live self-identification
src/common/setup.py, src/common/common/spec_implementation/README.md
cfn-parameters.json, cfn-tags.json, samconfig.toml, template.yaml, openapi.yaml
.github/workflows/                              # check effective deploy/app/publish paths
scripts/slack_app/, scripts/github_app_setup.py  # reuse existing tools; no new install path
tests/unit/                                     # identity-bearing expectations and regressions
```

**Structure decision:** Keep the existing single-repository layout. These paths are confirmed starting points, not an exemption for other active references. Do not change generic internal identifiers or SDK/model names that are not this agent's identity.

## Phase 0: Research

See [research.md](research.md) for five decisions covering naming and audit scope, catalog relationships, deployment and cutover, Slack, and GitHub app updates. Resolved the design choices from tracked config, workflow behavior and handbook guidance. Live app inventory, catalog relationships, and resource ownership must be confirmed by authorized operators before rollout; they are not assumed verified here.

## Phase 1: Design and rollout approach

1. **Baseline before edits.** Confirm the canonical repo, catalog System/Domain, designated AWS account/region and current stack/DNS ownership. Inventory existing Slack and GitHub app identities and permissions per the [data model](data-model.md); record no credentials. Missing baseline or conflicting ownership blocks rollout.
2. **Stage repository and AWS updates (FR-001/002/006).** Update current docs, persona, metadata and identity-bearing fixtures. Align deployment parameters/tags, local SAM base name, handbook and README with the effective CI name and new DNS label. Keep the existing deploy account, branch naming derivation and DNS zone. Publish the root component and TechDocs under the new key, refresh Backstage and reconcile any stale duplicate. Update spec 003's current relationship while preserving historical specs. Deploy through `Main`, keeping Slack manifest/settings changes off `main` until the new stack and receiver are ready.
3. **Update installations in place (FR-003/004/005).** Publish the Slack manifest/settings change through `Slack app` `apply` only after DNS/TLS and the receiver are provisioned. Verify Slack's challenge and test the existing user path. Update both tracked GitHub app manifests; app owners edit labels and project links on existing live apps through settings, not the creation script. An unavailable display name or a change requiring reinstallation or extra grants blocks acceptance; do not substitute an unapproved identity or replacement app.
4. **Verify and record.** Follow the [surface contract](contracts/identity-surfaces.md) and [quickstart](quickstart.md) for checks against FR-001–006 and SC-001–005. Do not accept stale service listings, new GitHub app activity as evidence, or old-name redirects. If an in-place update fails, repair/reapply on the same installation and repeat verification; never restore an unverified or deleted endpoint as a fallback.

## Complexity Tracking

None required. This is a metadata rename and endpoint cutover with existing tools, not an architectural change.
