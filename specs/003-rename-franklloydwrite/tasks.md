---
description: "Dependency-ordered implementation and rollout tasks for the FrankLloydWrite rename"
---

# Tasks: Rename Agent to FrankLloydWrite

**Feature branch**: `feature/003-rename-franklloydwrite`  
**Input**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [identity-surfaces.md](contracts/identity-surfaces.md), and [quickstart.md](quickstart.md).

**Tests**: Use the existing suite and the specified offline and live acceptance checks. Update identity-bearing expectations where necessary; no new test harness or deployment account is needed.

**Format**: `- [ ] TNNN [P?] [USn?] Description with file path`. Paths are repository-relative. `[P]` marks parallelizable work. In model citations the text after the dot is the field label. Keep live evidence in the restricted location selected in T002.

## Phase 1: Setup

- [X] T001 Prepare the existing Python 3.14/Pipenv, Git, AWS CLI, and SAM CLI environment from `Pipfile`, `Pipfile.lock`, and [quickstart.md](quickstart.md) §1; retain existing dependencies.
- [ ] T002 Coordinate authorized operators and restricted non-secret evidence storage using [quickstart.md](quickstart.md), `.github/workflows/main.yml`, and `.github/workflows/slack-app.yml`. Plan one implementation merge to `main` with the renamed AWS configuration and app definitions; do not pause Slack apply. Apply may run before the new receiver is ready (F1 remains open).

## Phase 2: Foundational (Blocking Prerequisites)

Missing access, incomplete inventory, a missing or misclassified System, or conflicting resource ownership blocks rollout; escalate to the relevant owner.

- [ ] T003 [P] Confirm the canonical repository and current Backstage registration using `catalog-info.yaml` and `specs/003-rename-franklloydwrite/catalog-info.yaml`. Confirm the target System resolves to the target Domain and identify stale registrations. Capture historical relationships in `specs/001-delegated-dev-persona/catalog-info.yaml` and `specs/002-speckit-implementation/catalog-info.yaml` for later diff checks.
- [ ] T004 [P] Confirm the designated AWS account/region and stack, resource, and DNS ownership against `.github/workflows/main.yml` and `cfn-parameters.json`. Stop for conflicting ownership; do not delete a stack or repeat the account move.
- [ ] T005 [P] Before deletion, inventory the old Slack workspace and installation using `apps/slack/manifest.yaml`, `apps/slack/settings.json`, and `.github/workflows/slack-app.yml`. Record app and bot identity, installed scopes, user access, events, labels, and URL without recording secrets.
- [ ] T006 [P] Before deletion, inventory all old agent-related GitHub apps and installations, including those not tracked by `apps/github/manifest.json` and `apps/github/implementation-manifest.json`. Record app/installation IDs, owners, roles, grants, repository selection mode and repositories, labels, and project links. Use read-only listings/settings, not newly generated app activity.

**Checkpoint**: Confirm comparable access baselines before Tom deletes the old apps. The new apps will have new IDs; roles, permissions, and access must match the baseline.

## Phase 3: User Story 1 — Recognize the agent in documentation and the catalog (P1)

**Goal**: Publish current GitHub docs and one current catalog component with working repository and TechDocs links (FR-001/002). Verification is independent of Slack and GitHub app acceptance; publication uses the combined merge in T020.

- [X] T007 [P] Update `README.md`, `docs/index.md`, and `docs/handbook/{00-index,01-features,03-configuration,05-ci-cd,08-slack-app,09-slack-messaging,10-guided-sessions,11-github}.md` for current identity, classification, deployment examples, and direct project links. Apply [data-model.md](data-model.md): `Agent identity.Display label`, `Agent identity.normalized base slug`, and `Agent identity.canonical GitHub repository`; use the deployment row and surface contract for stack/endpoint examples. Describe fresh app setup and do not suggest substitute names or new GitHub app activity for acceptance.
- [X] T008 [P] Update current branding in `src/common/setup.py` and the project issue link in `src/common/common/spec_implementation/README.md` per [data-model.md](data-model.md): `Agent identity.normalized base slug` and `Agent identity.canonical GitHub repository`. Preserve generic identifiers and historical context.
- [X] T009 [P] Update `catalog-info.yaml` per [data-model.md](data-model.md): `Backstage Component.Entity key`, `Backstage Component.title`, `Backstage Component.system reference`, `Backstage Component.repository slug/link`, `Backstage Component.TechDocs reference`, and `Backstage Component.existing type/lifecycle/owner`. Establish Domain through the System, not a Component field or duplicate entity.
- [X] T010 [P] Update the System and Component relationship in `specs/003-rename-franklloydwrite/catalog-info.yaml` per [data-model.md](data-model.md): `Backstage Component.system reference` and `Backstage Component.Entity key`. Leave specs 001 and 002 relationships unchanged.
- [ ] T011 After T020, refresh Backstage from `catalog-info.yaml`, publish TechDocs via `.github/workflows/techdocs-docs.yml` for the new key, and have the catalog owner reconcile stale registrations. Dispatch TechDocs on current `main` if needed; do not create an old-key alias or repair historical relationships.
- [ ] T012 [P] Verify the published README and changed handbook pages per [quickstart.md](quickstart.md) §4. Inspect original link targets; reject old-slug redirects and stale branding (SC-001/002).
- [ ] T013 [P] Verify catalog and TechDocs from `catalog-info.yaml` and `.github/workflows/techdocs-docs.yml`: one current Component, correct System → Domain, working repository and Docs links, correct spec 003 relationship, and unchanged historical relationships (SC-001/003).

## Phase 4: User Story 2 — Recognize the agent in Slack (P1)

**Goal**: Deploy the renamed AWS stack and verify the new Slack installation against the ready receiver (FR-003/005/006).

- [X] T014 [P] Update `src/agent/persona.md` per [data-model.md](data-model.md): `Agent identity.persona self-name`. Preserve role, behavior, and real SDK/model references.
- [X] T015 [P] Align `cfn-parameters.json`, `cfn-tags.json`, and `samconfig.toml` per [data-model.md](data-model.md): `AWS deployment.Designated account/region`, `AWS deployment.stack name`, `AWS deployment.branch`, `AWS deployment.HTTPS hostname/path`, and `AWS deployment.classification parameters/tags`. Set domain `platform` and system `engineering-agents`; keep the DNS suffix, zone, branch derivation, and account targeting. Trace effective names through `.github/workflows/main.yml` and `.github/workflows/branch.yml`.
- [X] T016 [P] Update identity metadata in `template.yaml` and `openapi.yaml` per [data-model.md](data-model.md): `Agent identity.normalized base slug` and `AWS deployment.HTTPS hostname/path`. Keep the route, auth/signing, event schema, and resource wiring.
- [X] T017 [P] Prepare the fresh Slack app definition in `apps/slack/manifest.yaml` and `apps/slack/settings.json` per [data-model.md](data-model.md): `Slack installation.Workspace`, `Slack installation.app ID`, `Slack installation.bot identity`, `Slack installation.installed scope set`, `Slack installation.event subscriptions`, `Slack installation.app/bot labels`, and `Slack installation.event URL`. Match baseline access and event types; use the new app identity.
- [X] T018 [P] Update identity-bearing label and address expectations in `tests/unit/test_slack_commands.py` and `tests/unit/test_slack_definition.py` alongside T017.
- [ ] T019 Validate the combined candidate per [quickstart.md](quickstart.md) §2: run `pipenv run test-unit`, `sam validate --lint`, `pipenv run slack-app check`, and T027. Inspect the built Slack manifest and compare scopes/events to T005. Resolve failures before merging.
- [ ] T020 Merge the complete validated rename once to `main`, including renamed deployment configuration, docs/catalog, app definitions, and matching tests. Use `.github/workflows/main.yml` for the first deployment in the designated account. Do not publish a docs-only MVP to `main` or pause `.github/workflows/slack-app.yml`.
- [ ] T021 Before Slack sign-off, check the deployed stack and hostname against `cfn-parameters.json`, `openapi.yaml`, and [quickstart.md](quickstart.md) §3. Confirm stable CloudFormation status in the designated account/region, classification parameters and tags (`platform` / `engineering-agents`), DNS resolution, valid TLS, and receiver reachability on the expected route. Record readiness; an unsigned response is not proof of signed delivery (SC-005).
- [ ] T022 Have the authorized operator provision the new Slack app/installation per `docs/handbook/08-slack-app.md` and verify `.github/workflows/slack-app.yml` targets the new app ID. Verify the exact configured URL and subscription status, completing Slack's URL challenge if prompted. Apply may already have run before T021; do not count an early apply as readiness or sign-off. If needed, retry verification/apply on the new app once the receiver is ready.
- [ ] T023 Check the new app and bot labels and an existing user's reply per [quickstart.md](quickstart.md) §4, and compare scopes, access, and event types to T005. If the new app cannot verify the URL or deliver a reply, block acceptance, fix the new deployment, and retry without widening access. Do not fall back to the deleted deployment (SC-001/004/005).

## Phase 5: User Story 3 — Recognize the agent's GitHub apps (P1)

**Goal**: Install newly created apps for every inventoried role with the same permissions and repository access (FR-004/005). Use live listings and direct project links, not new app activity, as evidence.

- [ ] T024 [P] Update the primary label and project URL in `apps/github/manifest.json` per [data-model.md](data-model.md): `GitHub app and installation.role qualifier`, `GitHub app and installation.display label`, and `GitHub app and installation.project URLs`. Preserve disabled webhooks, events, and default permissions.
- [ ] T025 [P] Apply those same fields and invariants to `apps/github/implementation-manifest.json` for the supporting app.
- [ ] T026 [P] Align identity assertions in `tests/unit/test_github_app_setup.py` with the primary manifest; retain safety assertions and do not invoke app creation as a test.
- [ ] T027 Validate both GitHub manifests per [quickstart.md](quickstart.md) §2: print the primary, parse the supporting JSON separately, and check names, links, permissions, events, and disabled webhooks.
- [ ] T028 After T020, have authorized owners create and install the new apps for each role from T006, including apps not tracked in Git. Per [data-model.md](data-model.md), record `GitHub app and installation.Stable app ID` and `GitHub app and installation.installation IDs and owners` for the new apps; preserve `GitHub app and installation.role qualifier`, `GitHub app and installation.granted permissions`, and `GitHub app and installation.repository-selection mode and selected repositories` from the baseline. Use the new `GitHub app and installation.display label` and `GitHub app and installation.project URLs`. Block acceptance if the required label or equivalent access cannot be obtained.
- [ ] T029 Recheck listings and original project-link targets against T006 per [quickstart.md](quickstart.md) §4. New IDs are expected; stale listings, redirecting project links, or changed roles, permissions, or repository access fail. Do not generate app activity for evidence (SC-001/002/004).

## Phase 6: Cross-Cutting Acceptance

- [ ] T030 Audit all active surfaces and the integrated repository per [quickstart.md](quickstart.md) §§2/4 and [spec.md](spec.md). Fix active stale references, preserve historical records and actual Claude references, and confirm the older spec relationships have no diff. Revalidate affected changes before publication. After deployment or Slack fixes, recheck the affected T021–T023 gates before Slack sign-off, including classification for deployment changes and URL verification and delivery after Slack reapply. An early apply does not waive readiness checks; never widen access to clear a failure.
- [ ] T031 Run combined offline validation per [quickstart.md](quickstart.md) §2 on integrated `main`: unit tests, Slack check, both GitHub manifest checks, and SAM validation.
- [ ] T032 Record pass, fail, or blocked for all four live surfaces plus deployment readiness per [identity-surfaces.md](contracts/identity-surfaces.md) and [quickstart.md](quickstart.md). Store sanitized before/after evidence and links in the restricted location. Sign off only when SC-001–005 pass; workflow success alone is insufficient.

## Dependencies & Execution Order

- T001 → T002 → T003–T006; capture baselines before deletion or rollout.
- Prepare T007–T010, T014–T018, and T024–T026 in parallel where practical. Complete T027 and T019 before the single implementation merge at T020.
- After T020, verify US1 (T011 → T012/T013) and US3 (T028 → T029) independently. Slack apply may run before T021; Slack sign-off requires T021 and successful verification and delivery in T022/T023.
- All story checkpoints → T030 → T031 → T032. Repeat affected live checks after any fix.

## Implementation Strategy

Develop and validate the three stories together for one release. The merge triggers a fresh deployment; the authorized operators provision new app installations with baseline access. Verify each surface independently, but do not close the rename until all live checks pass. Receiver readiness gates Slack sign-off, not the unpaused apply workflow (F1 remains open).
