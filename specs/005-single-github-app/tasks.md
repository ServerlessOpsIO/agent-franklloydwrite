---
description: "Dependency-ordered implementation tasks for Single GitHub App"
---

# Tasks: Single GitHub App

**Input**: Design documents in `specs/005-single-github-app/`  
**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [GitHub App contract](contracts/github-app.md), [quickstart.md](quickstart.md)  
**Tests**: The spec requires automated failure and correction regressions and two live staging checks. Write contract assertions before changing production wiring; verify that new assertions fail for the expected pre-change reasons and that existing behavior regressions continue to pass.

**Organization**: One user story; repository paths in tasks are relative to the root. `[P]` marks tasks that can run concurrently with the other tasks in their wave after prerequisites are met.

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Prepare the existing development environment without adding dependencies.

- [ ] T001 Set up Python 3.14, Pipenv and AWS SAM CLI lint support; install the locked dev dependencies from `Pipfile.lock` with `pipenv sync --dev` and record the pre-change local test and lint baseline from `specs/005-single-github-app/quickstart.md` in `specs/005-single-github-app/validation.md`, without live credentials.

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Confirm the shared interfaces that the story must reuse unchanged.

- [ ] T002 Trace the shared deployment inputs from `cfn-parameters.json` through `template.yaml` to the existing environment/Secrets Manager lookup in `src/common/common/github/app.py`; confirm the CI mapping does not opt into implementation and identify the agent, both coordinator deployments, and runner boundary for the contract assertions. Keep the CI mapping, shared lookup, and dependencies unchanged.

**Checkpoint**: Baseline and shared interfaces established; begin the story's test wave.

## Phase 3: User Story 1 - Configure one GitHub App for the agent (Priority: P1) — MVP

**Goal**: One protected credential pair and one registration manifest support both workflows without changing token limits, authorization, denial handling, or runner isolation.

**Independent Test**: Deploy to authorized staging with only the shared pair and existing rollout prerequisites on one approved repository. Confirm a normal App-backed document PR and an authorized implementation reaching its ready-for-review notice use the same App. Run automated missing-input, scope, denial, correction, and isolation checks without live credentials.

### Tests for User Story 1

- [ ] T003 [P] [US1] Test the deployment interface contract using the tag-aware loader in `tests/unit/spec_implementation/test_infrastructure.py`: evaluate the actual conditions for every row, varying each missing credential and each non-credential gate independently; assert the defaults, client ID pattern, `NoEcho`, unchanged CI mapping, one guarded key store (`GitHubAppKeyStore.SecretString` references only `GitHubAppPrivateKey`), matching env and exact-secret grants for the agent and both Lambdas, absence of retired wiring, and no App env, secret binding or IAM access for Slack or either runner role.
- [ ] T004 [P] [US1] Test the registration/CLI contract in `tests/unit/test_github_app_setup.py`: assert the exact manifest union from `specs/005-single-github-app/contracts/github-app.md` independently of runtime constants, existing identity/private registration/inactive webhook/no events, the default read-only `manifest` command behavior, and absence of `apps/github/implementation-manifest.json`; keep the protected CLI key handling checks.
- [ ] T005 [P] [US1] Test the publishing token contract in `tests/unit/test_github_app.py` and `tests/unit/test_publishing.py`: use fake shared environment and Secrets Manager values through the default publishing composition, and assert the literal contract permissions and one target repository on the token request. Verify missing installation and denied permission cases retain their refusal outcome without publishing, retrying under another App, or widening the token. In `tests/unit/test_repositories.py`, assert the existing anonymous public read makes no App token request.
- [ ] T006 [P] [US1] Test the conversational read contract in `tests/unit/spec_implementation/test_route.py`: exercise the production `ReadingApp` construction with the shared environment and fake secret/HTTP, pin the exact single-repository read profile and verify no writes; check signed requester, empty/unmapped principals, and repository refusals and the non-disclosing issue-open response for missing installation or denied permission, with no fallback or runner launch.
- [ ] T007 [P] [US1] Test the coordinator contract in `tests/unit/spec_implementation/test_github_transport.py`: exercise the production coordinator factory with the shared environment and fake secret/HTTP, pin the exact write-profile token payload and one repository, and prove bot identity comes from the authenticated App. Remove its retired-manifest assertion (covered by T004); retain and extend denial traces to prove there is no alternate App, broader token, or progression past a refused required action.
- [ ] T008 [P] [US1] In `tests/unit/spec_implementation/test_dispatcher.py`, capture actual ECS job overrides and assert no App credentials or secret reference reach the runner; in `tests/unit/spec_implementation/test_delivery_contract.py`, `tests/unit/spec_implementation/test_checks_contract.py`, and `tests/unit/spec_implementation/test_review_contract.py`, retain or fill coverage for refused pushes, unreadable required checks, authorized bounded check/review corrections, and no publication on stale or unauthorized corrections. Keep replay, protected-path, and runner regressions green.

### Implementation for User Story 1

- [ ] T009 [P] [US1] In `template.yaml`, retain the two shared inputs and existing `GitHubAppKeyStore` logical ID, rename the credential predicate to `GitHubAppConfigured`, combine it with the unchanged implementation gates, and remove the retired parameters and implementation-only store. Bind the agent and enabled `FollowSpecImplementationFunction` and `ServeSpecRunnerFunction` to `GITHUB_APP_CLIENT_ID` and `GITHUB_APP_KEY_SECRET_ARN` and exact shared-secret `GetSecretValue` grants; remove the duplicate agent App key grant, keep ingress gated separately, and preserve the Slack/runner credential boundary. Implement `data-model.md`: `Shared GitHub App.Client ID`, `Shared credential pair.GitHubAppClientId`, `Shared credential pair.GitHubAppPrivateKey`, `Implementation configuration and run (unchanged).Enable flag`, `Implementation configuration and run (unchanged).approved repositories`, and `Implementation configuration and run (unchanged).runner tag`.
- [ ] T010 [P] [US1] In `src/common/common/spec_implementation/github.py`, remove the old environment constants and credential lookup override; inherit the shared `App` defaults from `src/common/common/github/app.py` with no fallback. Preserve explicit injection, both implementation permission overrides, bot derivation, repository-bounded token requests, expiry/cache, and current denial classification; leave publishing's narrower profile and anonymous reading unchanged. Implement the shared binding subject to `data-model.md`: `Shared GitHub App.App bot identity as returned by GitHub`, `Repository installation and token.Installation identity`, `Repository installation and token.selected repository`, `Repository installation and token.token permission profile`, and `Repository installation and token.expiry`.
- [ ] T011 [P] [US1] Update `apps/github/manifest.json` to the exact registration permissions in the contract while preserving name, project URL, private registration, inactive webhook and no events; remove `apps/github/implementation-manifest.json` and keep `scripts/github_app_setup.py` defaulting to the retained manifest. Implement `data-model.md`: `Shared GitHub App.registration permissions`.
- [ ] T012 [US1] Verify the integrated production composition in `src/agent/publishing.py`, `src/agent/implementation.py` and `src/handlers/FollowSpecImplementation/function.py`: both Lambda deployments use the existing coordinator factory, conversational reads use `ReadingApp`, and publishing uses `App` without a separate credential path. Keep the shared binding behind unchanged guards and persistence boundaries in `src/common/common/spec_implementation/identity.py`, `src/common/common/spec_implementation/delivery.py`, and `src/common/common/spec_implementation/state.py`, applying `data-model.md`: `Implementation configuration and run (unchanged).principal map`, `Implementation configuration and run (unchanged).protected paths`, and the grouped entry `Implementation configuration and run (unchanged).existing recorded target IDs, progress and checkpoints` (covering `Implementation configuration and run (unchanged).existing recorded target IDs`, `Implementation configuration and run (unchanged).progress`, and `Implementation configuration and run (unchanged).checkpoints`). No run migration, state shape, runner capabilities, or request-interface changes.
- [ ] T013 [P] [US1] Update `docs/handbook/03-configuration.md`, `docs/handbook/04-architecture.md`, and `docs/handbook/02-creating-a-component.md` to describe the one pair and key store, protected CI sources, reader boundaries, unchanged opt-in gates, and removal of obsolete overrides; clarify that removing either credential disables both authenticated paths, while turning off the implementation flag preserves publishing.
- [ ] T014 [P] [US1] Update `docs/handbook/11-github.md` and `src/common/common/spec_implementation/README.md` for one supported registration, existing-App settings and installation approval on selected repositories, manifest grants versus the three runtime scopes, shared-key rotation and two-workflow smoke checks, and application of the existing rollout gate in `specs/002-speckit-implementation/validation.md` using the shared App. Remove separate-App instructions from active guidance without rewriting historical records.

**Checkpoint**: One deployable story increment; proceed to local qualification and staging acceptance.

## Phase 4: Polish & Cross-Cutting Concerns

- [ ] T015 Audit active source, deployment and operator references for retired parameters, env aliases, the duplicate secret, obsolete permission counts and the deleted manifest; verify `template.yaml`, `cfn-parameters.json`, and `docs/handbook/11-github.md` agree. Run the manifest CLI, focused suites, full `pipenv run test-unit`, and `sam validate --lint` per `specs/005-single-github-app/quickstart.md`; record sanitized results and runner isolation evidence in `specs/005-single-github-app/validation.md`.
- [ ] T016 With authorized staging access, confirm installation permission approval, the approved repository and all existing rollout prerequisites, then execute both live actions in `specs/005-single-github-app/quickstart.md`. Record commit, repository, PR/issue links, same App actor, check results, ready-for-review notice, and absence of merge/default-branch updates in `specs/005-single-github-app/validation.md`; omit secrets and private content. If access or prerequisites are unavailable, record the blocker and leave staging acceptance pending; do not waive the existing T032 rollout gate. Track remaining T032 live evidence separately as a release activity, not as part of T016 or single-App feature acceptance.

## Dependencies & Execution Order

- **Phase/story graph**: Setup (T001) → Foundational (T002) → US1 (P1) → Polish/local qualification (T015) → staging acceptance (T016). There are no other stories.
- **Within US1**: T003–T008 can start together after T002. T009–T011 can run together only after the T003–T008 test wave confirms the new contract assertions fail for the expected pre-change reasons and existing behavior regressions still pass; T012 verifies their integration. T013–T014 can run together against the finalized wiring and manifest after T012. T015 waits for all US1 tasks; T016 also requires an authorized staging stack, approved GitHub installation, and prior rollout prerequisites.

## Parallel Example: User Story 1

- **Test wave**: One worker takes T003 (deployment assertions), another T004 (registration CLI), and the remaining workers take T005–T008 (disjoint publishing, route, transport, and coordinator/runner suites).
- **Implementation wave**: Assign T009 (SAM), T010 (transport), and T011 (manifests) to separate workers; join at T012, then split T013 (configuration/architecture handbook) and T014 (GitHub/operator guidance).

## Implementation Strategy

**MVP first**: Deliver Setup, Foundation and all of US1. Qualify locally, then stop at the live acceptance gate until both staging workflows are verified with the same App. Do not enable production implementation until the existing rollout gate is satisfied.

**Incremental delivery**: Establish contract assertions first, land the template/runtime/registration changes as one compatible increment, then complete operator guidance and record local and staging evidence. Keep implementation off on normal stacks throughout.
