---
description: "Dependency-ordered implementation and rollout tasks for the FrankLloydWrite rename"
---

# Tasks: Rename Agent to FrankLloydWrite

**Feature branch**: `feature/003-rename-franklloydwrite`  
**Input**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [identity-surfaces.md](contracts/identity-surfaces.md), and [quickstart.md](quickstart.md).

**Tests**: Use the existing suite and the specified offline and live acceptance checks. Update identity-bearing expectations where necessary; no new test harness, app installation, or deployment account is needed.

**Format**: `- [ ] TNNN [P?] [USn?] Description with file path`. Paths in tasks are repository-relative unless noted. `[P]` marks work that can proceed alongside other ready tasks without conflicting edits. In model citations, the text after the dot is the field label from the entity's table row. Record live evidence in the restricted location selected in T002; paths in evidence tasks identify sources or procedures, not where to publish live inventory.

## Phase 1: Setup (Shared Infrastructure)

- [ ] T001 Prepare the existing Python 3.14/Pipenv, Git, AWS CLI, and SAM CLI environment from `Pipfile`, `Pipfile.lock`, and `specs/003-rename-franklloydwrite/quickstart.md` §1; retain the existing dependencies.
- [ ] T002 Use `specs/003-rename-franklloydwrite/quickstart.md`, `.github/workflows/main.yml`, and `.github/workflows/slack-app.yml` to coordinate authorized operators, select a restricted location for non-secret evidence, and plan two Slack rollout stages: deploy the receiver first, then publish the Slack definition. Never push the new Slack files to `main` before receiver readiness; apply can run on push, dispatch, or schedule.

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Capture verifiable pre-change baselines before edits or publication. Missing access, incomplete inventory, a missing or misclassified System, or conflicting resource ownership blocks rollout; escalate to the relevant owner rather than guessing.

- [ ] T003 [P] Confirm the canonical repository and current Backstage registration using `catalog-info.yaml` and `specs/003-rename-franklloydwrite/catalog-info.yaml`; have the catalog owner confirm the target System resolves to the target Domain and identify the stale registration if present. Capture the historical relationships in `specs/001-delegated-dev-persona/catalog-info.yaml` and `specs/002-speckit-implementation/catalog-info.yaml` for later diff checks.
- [ ] T004 [P] Confirm the designated AWS account/region and current stack, resource, and DNS ownership against `.github/workflows/main.yml` and `cfn-parameters.json`; determine whether the target stack already exists and owns the expected resources or must be deployed through Main. Stop for conflicting ownership; do not delete a stack or repeat the account move.
- [ ] T005 [P] Inventory the live Slack workspace and existing app/installation before edits using `apps/slack/manifest.yaml`, `apps/slack/settings.json`, and `.github/workflows/slack-app.yml` as reference. Confirm the recorded `SLACK_APP_ID` matches, and capture bot identity, installed scopes, user access, event subscriptions, labels, and the current URL without recording secrets.
- [ ] T006 [P] Inventory all live agent-related GitHub apps and installations, not just those described in `apps/github/manifest.json` and `apps/github/implementation-manifest.json`; record stable app and installation IDs, installation owners, roles, grants, repository selection mode and repositories, labels, and project links. Use read-only listings/settings, not newly generated app activity.

**Checkpoint**: Confirm the baselines and operator access are sufficient to compare the same live installations after the rename.

## Phase 3: User Story 1 — Recognize the agent in documentation and the catalog (P1, MVP)

**Goal**: Publish current GitHub documentation and exactly one current catalog component with working repository and TechDocs links (FR-001/002).

**Independent test**: Open the published README and handbook, inspect original project-link targets, and independently find the single current Backstage component. Follow its System and Domain and open its repository and Docs tab. No Slack or GitHub app rename is needed for this check.

- [ ] T007 [P] Update `README.md`, `docs/index.md`, and `docs/handbook/00-index.md`, `docs/handbook/01-features.md`, `docs/handbook/03-configuration.md`, `docs/handbook/05-ci-cd.md`, `docs/handbook/08-slack-app.md`, `docs/handbook/09-slack-messaging.md`, `docs/handbook/10-guided-sessions.md`, and `docs/handbook/11-github.md` for the current identity, classification, deployment examples, and direct project links. Apply [data-model.md](data-model.md): `Agent identity.Display label`, `Agent identity.normalized base slug`, and `Agent identity.canonical GitHub repository`; use the deployment row and surface contract for stack/endpoint examples. Clearly distinguish the in-place rename from fresh app setup and remove any suggestion of a substitute display name or new GitHub app activity for this rollout.
- [ ] T008 [P] Update current agent branding in `src/common/setup.py` and the maintained project issue link in `src/common/common/spec_implementation/README.md` per [data-model.md](data-model.md): `Agent identity.normalized base slug` and `Agent identity.canonical GitHub repository`. Preserve generic package identifiers and historical context.
- [ ] T009 [P] Update `catalog-info.yaml` following [data-model.md](data-model.md): `Backstage Component.Entity key`, `Backstage Component.title`, `Backstage Component.system reference`, `Backstage Component.repository slug/link`, `Backstage Component.TechDocs reference`, and `Backstage Component.existing type/lifecycle/owner`. Establish Domain through the existing System, not a Component-level domain field or a duplicate organizational entity.
- [ ] T010 [P] Update the System and Component relationship in `specs/003-rename-franklloydwrite/catalog-info.yaml` per [data-model.md](data-model.md): `Backstage Component.system reference` and `Backstage Component.Entity key` (including the spec relationship rules); leave `specs/001-delegated-dev-persona/catalog-info.yaml` and `specs/002-speckit-implementation/catalog-info.yaml` historical and unchanged.
- [ ] T011 Publish the US1 changes to `main` without the staged Slack files; refresh Backstage from `catalog-info.yaml`, publish TechDocs via `.github/workflows/techdocs-docs.yml` for the new entity key, and have the catalog owner reconcile any stale duplicate registration. Dispatch a current `main` TechDocs run if needed; do not create an old-key alias or repair the historical relationships.
- [ ] T012 [P] Verify published `README.md` and `docs/handbook/00-index.md` plus the changed handbook pages using `specs/003-rename-franklloydwrite/quickstart.md` §4. Inspect the original project-link targets before following them; reject old-slug redirects and stale branding (SC-001/002).
- [ ] T013 [P] Verify live catalog ingestion and Docs using `catalog-info.yaml` and `.github/workflows/techdocs-docs.yml`. Search old and new names, confirm exactly one current Component, follow the System → Domain chain, open the repository and Docs, and confirm the spec 003 relationship and unchanged historical diff (SC-001/003).

## Phase 4: User Story 2 — Recognize the agent in Slack (P1)

**Goal**: Bring up the renamed AWS stack and receiver before changing the same Slack installation's labels and event URL (FR-003/005/006).

**Independent test**: Confirm stack and receiver readiness, then verify Slack's URL challenge and the existing app/bot labels. As an existing user, ask “What is your name?” and confirm the reply and unchanged installation/access without authorizing anything new. Backstage and GitHub app listings are not prerequisites for this check.

- [ ] T014 [P] Set the runtime self-name in `src/agent/persona.md` per [data-model.md](data-model.md): `Agent identity.persona self-name`. Preserve the existing role, behavior, and real SDK/model references.
- [ ] T015 [P] Align `cfn-parameters.json`, `cfn-tags.json`, and `samconfig.toml` per [data-model.md](data-model.md): `AWS deployment.Designated account/region`, `AWS deployment.stack name`, `AWS deployment.branch`, `AWS deployment.HTTPS hostname/path`, and `AWS deployment.classification parameters/tags`. Set the AWS classification parameters and tags to domain `platform` and system `engineering-agents`; leave the DNS suffix unchanged. Trace the effective deploy names through `.github/workflows/main.yml` and `.github/workflows/branch.yml`, not just the local SAM base name. Keep branch/resource derivation and the existing DNS zone and account targeting.
- [ ] T016 [P] Update active identity-bearing descriptions and titles in `template.yaml` and `openapi.yaml` per [data-model.md](data-model.md): `Agent identity.normalized base slug` and `AWS deployment.HTTPS hostname/path`. Keep the existing Slack route, auth/signing, event schema, and resource wiring.
- [ ] T017 [P] Stage the in-place Slack definition locally in `apps/slack/manifest.yaml` and `apps/slack/settings.json` per [data-model.md](data-model.md): `Slack installation.Workspace`, `Slack installation.app ID`, `Slack installation.bot identity`, `Slack installation.installed scope set`, `Slack installation.event subscriptions`, `Slack installation.app/bot labels`, and `Slack installation.event URL`. Preserve installed access and event types; leave both files off `main` until T021 passes.
- [ ] T018 [P] Update only identity-bearing label and address expectations/fixtures in `tests/unit/test_slack_commands.py` and `tests/unit/test_slack_definition.py` to match the Slack contract; publish those changes with T017 in the second stage so the first-stage Main suite still matches the first-stage Slack files.
- [ ] T019 Check the two staged revisions independently using `Pipfile` and `specs/003-rename-franklloydwrite/quickstart.md` §2. Run `pipenv run test-unit` on each revision, `sam validate --lint` on the deploy revision, and `pipenv run slack-app check` on the cutover revision; inspect the built Slack manifest and diff it for unchanged scopes and event types against `apps/slack/manifest.yaml` and the baseline. Resolve failures before publishing either revision.
- [ ] T020 Publish only the receiver/deploy changes from T014–T016 to `main` for `.github/workflows/main.yml`; leave `apps/slack/manifest.yaml`, `apps/slack/settings.json`, and their updated expectations unpublished. Deploy or update the expected stack through Main in the confirmed account, not by renaming a stack in place or recreating the deleted deployment.
- [ ] T021 Gate the cutover using `cfn-parameters.json`, `openapi.yaml`, and `specs/003-rename-franklloydwrite/quickstart.md` §3: verify the deployed name and configured hostname against the contract, confirm the deployed CloudFormation classification parameters and tags use domain `platform` and system `engineering-agents` per [data-model.md](data-model.md), verify successful stable CloudFormation status in the designated account/region, DNS resolution, valid TLS, and receiver reachability on the expected route. An unsigned response can show reachability, not signed delivery. Record readiness before T022 (SC-005).
- [ ] T022 After T021 passes, publish `apps/slack/manifest.yaml`, `apps/slack/settings.json`, and the matching T018 expectations to `main`; confirm `.github/workflows/slack-app.yml` runs `apply` against the baseline `SLACK_APP_ID` (dispatch `apply` on `main` if needed). Verify the exact installed event URL and subscription status, completing Slack's manual challenge if prompted per `docs/handbook/08-slack-app.md`. Do not use `create` or reinstall.
- [ ] T023 Check the new Slack app and bot labels, run the previously authorized user message check in `specs/003-rename-franklloydwrite/quickstart.md` §4, and compare scopes, access, and event types to T005. If the new app cannot verify its event URL or deliver a reply, mark acceptance blocked. Fix the new deployment and retry the failed check without widening access. Do not fall back to the deleted deployment (SC-001/004/005).

## Phase 5: User Story 3 — Recognize the agent's GitHub apps (P1)

**Goal**: Rename every inventoried GitHub app in place and keep each supporting role and access grant (FR-004/005).

**Independent test**: Inspect all current app and installation listings, compare IDs, roles, permissions, and repository access to the baseline, and follow each displayed project link from its original target. Do not generate activity as any agent app. No Slack or Backstage change is needed for this check.

- [ ] T024 [P] Update the primary app label and project URL fields in `apps/github/manifest.json` per [data-model.md](data-model.md): `GitHub app and installation.role qualifier`, `GitHub app and installation.display label`, and `GitHub app and installation.project URLs`. Preserve disabled webhook delivery, events, and default permissions.
- [ ] T025 [P] Update the supporting app label and project URL fields in `apps/github/implementation-manifest.json` per [data-model.md](data-model.md): `GitHub app and installation.role qualifier`, `GitHub app and installation.display label`, and `GitHub app and installation.project URLs`. Preserve disabled webhook delivery, events, and default permissions.
- [ ] T026 [P] Align identity-bearing assertions in `tests/unit/test_github_app_setup.py` with the primary manifest contract (label and direct project URL); retain existing safety assertions and do not invoke app creation.
- [ ] T027 Validate `apps/github/manifest.json` and `apps/github/implementation-manifest.json` via `specs/003-rename-franklloydwrite/quickstart.md` §2: run the existing unit suite, print the primary manifest and parse the supporting JSON separately, verify both definitions against the contract, and review the diff for unchanged permissions, events and disabled webhooks.
- [ ] T028 Publish `apps/github/manifest.json`, `apps/github/implementation-manifest.json`, and the updated `tests/unit/test_github_app_setup.py`; have authorized owners edit labels and project links in the live settings of every app from T006, including additional apps not tracked in Git. Follow [data-model.md](data-model.md): `GitHub app and installation.Stable app ID`, `GitHub app and installation.installation IDs and owners`, `GitHub app and installation.role qualifier`, `GitHub app and installation.display label`, `GitHub app and installation.project URLs`, `GitHub app and installation.granted permissions`, and `GitHub app and installation.repository-selection mode and selected repositories`. Do not use `scripts/github_app_setup.py` to create anything; block if the required label is unavailable or the update would require reinstalling or changing grants.
- [ ] T029 Recheck all live listings and project links against T006 using `specs/003-rename-franklloydwrite/quickstart.md` §4. Reject stale listings, redirecting project links, or changed installations, roles, permissions or repository access; distinguish a service-generated slug change from a change in stable IDs. Do not generate commits, PRs, issue edits, or other app activity for evidence (SC-001/002/004).

## Phase 6: Polish & Cross-Cutting Acceptance

- [ ] T030 Review the integrated repository and all active surfaces for old names, variants, stale classification and redirecting project links per `specs/003-rename-franklloydwrite/quickstart.md` §§2/4 and `specs/003-rename-franklloydwrite/spec.md`. Include matches beyond the known paths and generated identifiers; fix any active references, preserve historical records and actual Claude model/SDK references, and rerun affected checks. Before publishing deployment or Slack fixes to `main`, repeat the affected staged validation and release steps T019–T023: publish any corrected receiver configuration first, then pass T021 for the receiver targeted by the corrected Slack definition before publishing that definition and matching expectations. Recheck classification parameters/tags whenever deployment classification is affected, and rerun T023 after any Slack reapply. Confirm earlier spec relationships still have no diff.
- [ ] T031 Run the final combined offline validation from `specs/003-rename-franklloydwrite/quickstart.md` §2 on the integrated `main` revision: `pipenv run test-unit`, `pipenv run slack-app check`, both GitHub manifest checks, and `sam validate --lint`.
- [ ] T032 Record pass, fail, or blocked for all four live surfaces plus the deployment gate using `specs/003-rename-franklloydwrite/contracts/identity-surfaces.md` and `specs/003-rename-franklloydwrite/quickstart.md`. Include sanitized before/after evidence and run/page links in the restricted location. Sign off only when SC-001–005 all pass; workflow success alone is insufficient.

## Dependencies & Execution Order

- Setup: T001 → T002. Foundation: T003–T006 can run together after T002; all four must finish before story work.
- **US1**: T007–T010 → T011 → T012/T013.
- **US2**: T014–T018 → T019 → T020 → T021 → T022 → T023. The deployment cutover, not US1 or US3, is the release gate for Slack.
- **US3**: T024–T026 → T027 → T028 → T029.
- All three stories are P1; story numbering gives the default single-operator order, not inter-story dependencies. Keep release changesets separate and coordinate writes to `main`. If another story ships between the two Slack stages, repeat relevant checks on the rebased cutover revision and do not bypass T021.
- All three story checkpoints → T030 → T031 → T032. If a fix changes a previously verified surface, rerun its live checks before sign-off.

### Parallel execution examples

- **US1**: After the baseline, assign T007 (published docs), T008 (package/maintainer copy), T009 (root Component), and T010 (current spec resource) to separate workers. After T011, GitHub docs and Backstage checks T012/T013 can run side by side.
- **US2**: Prepare persona T014, deployment files T015, template/API metadata T016, Slack source T017, and Slack expectations T018 independently. Review both revisions together in T019; never parallelize the live deploy and Slack cutover.
- **US3**: Edit the primary manifest T024, supporting manifest T025, and primary manifest assertions T026 in parallel; join at T027 before any live settings changes.

## Implementation Strategy

1. **MVP first**: Complete setup, baseline, and US1; demo the live README/handbook and Backstage results independently.
2. **Incremental delivery**: Complete US2 in two release stages and verify the existing Slack user path. Complete US3 via separate source and live settings updates. Teams may develop the independent stories concurrently after the baseline.
3. **Feature acceptance**: The MVP is not full acceptance. Complete all P1 stories and cross-surface verification before closing the rename.
