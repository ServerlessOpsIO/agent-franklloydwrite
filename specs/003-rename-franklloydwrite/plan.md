# Implementation Plan: Rename Agent to FrankLloydWrite

**Branch**: `feature/003-rename-franklloydwrite` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: `specs/003-rename-franklloydwrite/spec.md`

## Summary

Update the agent's identity across GitHub documentation, Backstage, Slack and GitHub apps. Tom will delete the old apps; FrankLloydWrite will use new app registrations and installations with the same roles, permissions and access. Merge the rename once and deploy the renamed CloudFormation stack and Slack events hostname as a first deployment in the designated account. Keep earlier Backstage relationships historical. Do not repeat the repository rename or account move or change agent capabilities.

## Technical Context

| Area | Plan |
|---|---|
| Language/version | Python 3.14; Markdown, YAML, JSON and TOML for identity sources and docs. |
| Primary dependencies | Existing Claude Agent SDK and Bedrock AgentCore runtime, AWS SAM/CloudFormation, GitHub Actions, Backstage/TechDocs, Slack manifest tooling and GitHub App manifests/settings. No additions. |
| Storage | Existing repository files and service-managed app/catalog metadata. No application schema or data migration. |
| Testing | Existing pytest suite, Slack manifest offline checks, SAM lint, contextual old-name audit and live surface checks against a pre-change baseline. |
| Target platform | GitHub repository and org, Backstage catalog, existing Slack workspace with a new installation, designated AWS deployment account (AgentCore, Lambda and HTTPS events endpoint). |
| Project type | Deployed conversational agent plus operational documentation and configuration. |
| Performance goals | No new performance targets or behavioral changes; a previously authorized Slack user must get a reply from the new app. |
| Constraints | Carry forward existing roles, scopes, grants and repository access to the new installations; no GitHub app activity for proof; no account move; do not rewrite historical relationships. |
| Scale/scope | One agent, one current Backstage Component, one new Slack installation for the workspace, replacement GitHub apps for both tracked definitions and all additional live agent apps identified at baseline, one renamed production stack and events hostname. |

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

1. **Baseline before deletion.** Confirm the canonical repo, catalog System/Domain, designated AWS account/region and stack/DNS ownership. Capture non-secret evidence of existing Slack and GitHub app roles, permissions and access before Tom deletes the old apps. Missing baseline or conflicting ownership blocks rollout.
2. **Merge the rename once (FR-001/002/006).** Include the renamed AWS deployment configuration in the same merge as the documentation, catalog, app definitions, persona and matching fixtures. Deploy the new stack and receiver through `Main` in the designated account. Publish Backstage and TechDocs under `engineering-agents` in `platform`; reconcile any stale duplicate and update spec 003's current relationship while preserving earlier relationships.
3. **Install new apps (FR-003/004/005).** Authorized operators create and install the new Slack app and each replacement GitHub app, including supporting apps outside the tracked manifests. Carry forward the existing roles, scopes, permissions and access. Verify the new receiver's DNS, TLS and reachability before verifying the Slack event subscription. New app and installation IDs are expected; they are not acceptance invariants.
4. **Verify and record.** Verify the four published or installed surfaces and the new stack/receiver against FR-001–006 and SC-001–005. Do not accept stale service listings, new GitHub app activity as evidence, or old-name redirects. If the new Slack app cannot verify its event URL or deliver a reply to a previously authorized user, acceptance remains blocked. The operator fixes the new deployment and retries the failed check without widening scopes, permissions, or access. The deleted deployment is not a rollback target. DNS, TLS, and receiver reachability are required before Slack sign-off (CHK026). The workflow is not paused; Slack apply can still run before the receiver is ready (F1 remains open).

## Complexity Tracking

None required. This is a metadata rename and endpoint cutover with existing tools, not an architectural change.
