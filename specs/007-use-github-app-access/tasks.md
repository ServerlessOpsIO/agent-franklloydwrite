---
description: "Dependency-ordered implementation tasks for Use GitHub App Access"
---

# Tasks: Use GitHub App Access

**Feature branch**: `feature/007-use-github-app-access`  
**Input**: `specs/007-use-github-app-access/` — [plan](plan.md), [specification](spec.md), [research](research.md), [data model](data-model.md), [Slack/GitHub contract](contracts/slack-github-implementation.md), [quickstart](quickstart.md).  
**Tests**: Include the contract cases and regressions needed for the specification's acceptance tests and measurable outcomes. Add tests before their implementation and confirm new behavior cases fail against the current code; unchanged safeguards should continue passing.  
**Organization**: Shared setup and prerequisites precede story increments; paths are repository-relative. `[P]` denotes independent work on different files within the stated batch.

## Phase 1: Setup (Shared Infrastructure)

- [ ] T001 Sync the Python 3.14 Pipenv dev environment from `Pipfile`, then establish the pre-change pytest and SAM lint baseline using `specs/007-use-github-app-access/quickstart.md` and `template.yaml`; reuse the existing fakes, toolchain and dependency set.

## Phase 2: Foundational (Blocking Prerequisites)

**Goal**: Establish deployment compatibility and a verified Slack-only ingress boundary without adding services, credentials or storage.

- [ ] T002 [P] Update `tests/unit/spec_implementation/test_infrastructure.py` to check effective enablement with legacy overrides absent, empty and contradictory, feature off or App unconfigured, and verify no legacy env wiring or regression in existing Slack, resource and wake-up conditions.
- [ ] T003 [P] Add signed-ingress boundary regressions in `tests/unit/spec_implementation/test_identity.py`, `tests/unit/spec_implementation/test_route.py`, `tests/unit/handlers/ReceiveSlackEvent/test_function.py` and `tests/unit/handlers/AnswerSlackMessage/test_function.py`: accept valid Slack assertions with no linked ID; reject bad Slack signatures, nonmembers, wrong workspace, unsigned/bad/stale assertions, mismatched session/reply context, service principals, and trigger text appearing only in prompt history or attachments; retain separate signed wake-up routing.
- [ ] T004 [P] Update `template.yaml` to keep both legacy parameters as deprecated inert overrides, remove their env propagation and the list condition from `ImplementSpecs`, and preserve the feature-on, App-configured, Slack and wake-up prerequisites.
- [ ] T005 [P] Update `src/common/common/spec_implementation/identity.py` and `src/agent/implementation.py` to remove the runtime principal lookup and route only the verified Slack requester's own words; retain deterministic interception and separate signed wake-up, with no model authority to start work. Preserve existing membership and event verification in `src/handlers/ReceiveSlackEvent/function.py` and `src/handlers/AnswerSlackMessage/function.py`. Implement the [data-model.md](data-model.md) fields `Slack implementation request.principal`, `Slack implementation request.signed own message`, `Slack implementation request.session`, `Slack implementation request.time`, `Slack implementation request.reply context` (`kind`, team, channel, thread), and `Requester.github_user_id`.

**Checkpoint**: Both compatibility and ingress regression groups pass; deployment and identity gates are ready for workflow integration.

## Phase 3: User Story 1 — Start work and see the result (P1, MVP)

**Goal**: An unregistered verified Slack member can request an eligible issue on an App-accessible repository, see the queued start on both surfaces, and get one open PR on fresh success.

**Independent Test**: Run a fresh eligible issue with no lists and no linked GitHub ID, preferably outside `GitHubOrg`. Observe the pending queue acknowledgment, the confirmed issue start and Slack start in the originating thread without resubmission, then exactly one open, unmerged PR. Repeat with contradictory legacy overrides and exercise duplicate/resume without a second PR.

### Tests

- [ ] T006 [P] [US1] Extend `tests/unit/test_github_app.py`, `tests/unit/spec_implementation/test_github_transport.py` and `tests/unit/test_publishing.py` for exact installation discovery, repository and permission-profile scoping, case variants, same-name repositories under different owners, target-derived PR head filters, and unchanged fixed-org document publishing.
- [ ] T007 [P] [US1] Cover the Slack/GitHub success contract in `tests/unit/spec_implementation/test_entry_contract.py`, `tests/unit/spec_implementation/test_start_scenarios.py` and `tests/unit/spec_implementation/test_whole_way.py`: one supported issue from signed Slack, read-only admission, no reliance on legacy overrides, no GitHub ID on a fresh generation, canonical target through the worker and follow-up, and both start surfaces plus one open, unmerged PR; replay the request and resume without duplicating the PR.
- [ ] T008 [P] [US1] Cover queue/start ordering and replay in `tests/unit/spec_implementation/test_notice_contract.py`, `tests/unit/spec_implementation/test_notice_ledger.py` and `tests/unit/spec_implementation/test_journal.py`: queue acknowledgment is not start, confirm issue comment before sending Slack and launching, reconcile uncertain GitHub writes, deliver once per generation using the saved thread, retry definite Slack non-delivery only as bounded by policy, and handle interrupted sends, old records and resume-only publication without duplicate or historical notices.

### Implementation

- [ ] T009 [US1] Add implementation-only exact-target discovery and token issuance in `src/common/common/github/app.py` using the repository installation endpoint, a token narrowed to the single repository, and the existing `ReadingApp`/`ImplementationApp` profiles. Isolate the cache by normalized full target and profile; preserve the publisher's fixed-org behavior and skip its anonymous visibility probe in implementation mode. Implement [data-model.md](data-model.md) fields `GitHub target and installation.candidate owner/repo`, `GitHub target and installation.ephemeral App installation identity`, `GitHub target and installation.scoped token` and `GitHub target and installation.expiry`; never persist or log credentials or raw response bodies.
- [ ] T010 [US1] Update `src/common/common/spec_implementation/github.py`, `src/common/common/spec_implementation/resolve.py` and `src/common/common/spec_implementation/pull_requests.py` to use the same full slug for scoped handles, API paths and PR head-owner filters. Bind resolution to authoritative canonical metadata, fail closed on inconsistent targets without redirects or credential fallback, and retain the single initial issue-open gate. Enforce [data-model.md](data-model.md) fields `Slack implementation request.parsed issue target`, `GitHub target and installation.issue number`, `GitHub target and installation.resolved canonical slug`, `GitHub target and installation.repository ID`, `GitHub target and installation.issue ID`, `GitHub target and installation.issue type`, `GitHub target and installation.spec directory` and `GitHub target and installation.pinned main SHA`.
- [ ] T011 [US1] Remove the repository allowlist parser/wiring from `src/agent/implementation.py` and the constructor and approval check from `src/common/common/spec_implementation/start.py`; route parsed and recorded targets through full-slug hubs with the applicable credential profile. In `src/common/common/spec_implementation/start.py` and `src/common/common/spec_implementation/state.py`, retain existing keys and transition semantics and write admitted work with a canonical target and its saved Slack destination. Apply [data-model.md](data-model.md) fields `Implementation run.repository_id`, `Implementation run.spec_dir`, `Implementation run.run_id`, `Implementation run.generation`, `Implementation run.repository`, `Implementation run.issue fields`, `Implementation run.requester_principal`, `Implementation run.requester_github_user_id` (unset for new generations), `Implementation run.reply_context` and `Implementation run.Plan evidence/consent`.
- [ ] T012 [US1] Bind every recorded-run GitHub operation to the stored canonical slug and stable repository ID in `src/common/common/spec_implementation/start.py`, `src/common/common/spec_implementation/exchange.py`, `src/common/common/spec_implementation/delivery.py` and `src/common/common/spec_implementation/watch.py`; verify the ID before checkout, resume, publication or follow-up. Preserve isolation, protected publication, no merge, existing readiness checks and duplicate semantics for [data-model.md](data-model.md) fields `GitHub target and installation.repository ID`, `Implementation run.repository`, and `Implementation run.branch/job/PR/check evidence`.
- [ ] T013 [US1] In `src/common/common/spec_implementation/journal.py` and `src/common/common/spec_implementation/start.py`, make the existing read-back-confirmed `journal.START` an idempotent prerequisite for attempt launch and resume-only publication. Keep allowable preflight/branch steps and uncertain-write reconciliation. Implement [data-model.md](data-model.md) fields `Start milestone and notice.journal START` and `Implementation run.milestones`.
- [ ] T014 [US1] Implement the generation-scoped start delivery record and bounded retry policy in `src/common/common/spec_implementation/notices.py` using the existing persistence mechanism, persisting send state ahead of transport and treating interrupted sends as uncertain. Do not require a PR or backfill historical milestones. Apply [data-model.md](data-model.md) fields `Start milestone and notice.Slack notice` (keyed by run generation and start milestone), `Start milestone and notice.saved reply context`, `Start milestone and notice.delivery state`, `Start milestone and notice.attempts`, `Start milestone and notice.due time`, and `Start milestone and notice.receipt` (optional).
- [ ] T015 [US1] Integrate the start notice in `src/common/common/spec_implementation/start.py`, `src/common/common/spec_implementation/dispatch.py` and `src/common/common/spec_implementation/wording.py`: acknowledge the durable queue as pending issue confirmation, send the saved-thread milestone after durable confirmation and before launch on the normal path, preserve bounded follow-up and readiness/withdrawal ordering, and make `Workflow.invoked` internal progress only. Apply [data-model.md](data-model.md) fields `Implementation run.reply_context` and `Start milestone and notice.due time` without reopening terminal work or causing another PR.

**Checkpoint**: Demonstrate the success contract with fakes; complete US2 before enabling the broadened access in a deployment.

## Phase 4: User Story 2 — Keep existing safeguards in effect (P2)

**Goal**: Report definitive App access blockers without fallback or false progress, and preserve request, confirmation, correction, isolation and publication safeguards.

**Independent Test**: Against the enabled workflow, submit an inaccessible target and a nonexistent issue, inject admission and worker denials (including an unconfirmed start comment and mid-run revocation), and exercise disabled/unverified, invalid request, incomplete Plan, wrong confirmer, reviewer and protected-path cases. Expect a non-disclosing first refusal, sanitized confirmed-progress-only blockers thereafter and no unauthorized action, bypass or false completion.

### Tests

- [ ] T016 [P] [US2] Add negative contract cases in `tests/unit/spec_implementation/test_entry_contract.py`, `tests/unit/spec_implementation/test_issue_candidates.py` and `tests/unit/spec_implementation/test_github_transport.py`: identical inaccessible/nonexistent issue outcome, no later probes or GitHub mutations on initial failure, guidance for spec-only or zero/multiple targets, no Plan override on denied required reads, legitimate absence versus transient and definitive denial, and no anonymous, alternate-credential or broadened-scope attempts.
- [ ] T017 [P] [US2] Exercise wrong confirmer, valid original requester and stale Plan/resume revisions in `tests/unit/spec_implementation/test_start_scenarios.py`; in `tests/unit/spec_implementation/test_review_contract.py`, cover absent/unverified requester ID, unsupported claims, same-principal/same-generation legacy ID retention, positive explicit matches and unchanged role/reviewer eligibility.
- [ ] T018 [P] [US2] Inject worker denials for token issuance, target ID mismatch, checkout, issue comment confirmation, publication and readiness in `tests/unit/spec_implementation/test_dispatcher.py`, `tests/unit/spec_implementation/test_delivery_contract.py`, `tests/unit/spec_implementation/test_checks_contract.py` and `tests/unit/spec_implementation/test_direct_execution.py`. Assert no launch/start claim if the comment is unconfirmed, no protected publication, no retries for definitive denials, no false completion or stale start/ready signals, no rollback of confirmed work, and unchanged isolation, transient backoff and same-scope write reconciliation.

### Implementation

- [ ] T019 [P] [US2] Add a sanitized typed distinction between definitive access failure, transient failure and legitimate absence in `src/common/common/github/app.py` and `src/common/common/spec_implementation/github.py`. Classify using operation context and authoritative evidence, including ambiguous 404 on required resources; never renegotiate token scope, redirect, or switch credentials.
- [ ] T020 [P] [US2] Enforce a positive explicit requester-ID match in `src/common/common/spec_implementation/review.py` without changing repository-role or eligible-reviewer rules. Apply [data-model.md](data-model.md) `Implementation run.requester_github_user_id`; missing IDs and self-asserted identities never establish the exception.
- [ ] T021 [US2] Route definitive required-read denials through `src/common/common/spec_implementation/resolve.py`, `src/common/common/spec_implementation/evidence.py`, `src/common/common/spec_implementation/start.py` and `src/common/common/spec_implementation/wording.py`; keep the generic initial refusal (temporary guidance only for transient failure), and make later denials non-overridable rather than missing Plan evidence, empty results or consent.
- [ ] T022 [US2] Preserve stored-principal and revision-bound confirmation in `src/common/common/spec_implementation/start.py` and `src/common/common/spec_implementation/state.py`; only retain a previously verified GitHub ID on continuation/confirmation for the same recorded principal and generation. Apply [data-model.md](data-model.md) fields `Implementation run.requester_principal`, `Implementation run.generation`, `Implementation run.requester_github_user_id` and `Implementation run.Plan evidence/consent`.
- [ ] T023 [US2] Propagate typed denials from required operations in `src/common/common/spec_implementation/branch.py`, `src/common/common/spec_implementation/journal.py`, `src/common/common/spec_implementation/exchange.py`, `src/common/common/spec_implementation/delivery.py`, `src/common/common/spec_implementation/publisher.py`, `src/common/common/spec_implementation/pull_requests.py`, `src/common/common/spec_implementation/review.py`, `src/common/common/spec_implementation/checks.py` and `src/common/common/spec_implementation/watch.py`; distinguish real optional absence from required failure and keep uncertain writes reconciled at their original scope. Do not advance publication/readiness or undo earlier confirmed artifacts when blocked; preserve [data-model.md](data-model.md) `Implementation run.branch/job/PR/check evidence` and `Implementation run.milestones`.
- [ ] T024 [US2] Stop definitive denials via the existing workflow blocker in `src/common/common/spec_implementation/dispatch.py`, `src/common/common/spec_implementation/start.py`, `src/common/common/spec_implementation/notices.py` and `src/common/common/spec_implementation/wording.py`; keep transient backoff, report the blocked step and confirmed progress only, and suppress stale pending start/ready notices where misleading. Apply [data-model.md](data-model.md) fields `Implementation run.blocker` and `Start milestone and notice.delivery state`.

**Checkpoint**: Safeguard contract passes on fakes, including zero fallback/bypass and zero false completion in blocked cases.

## Phase 5: Polish & Cross-Cutting Concerns

- [ ] T025 [P] Update `src/common/common/spec_implementation/README.md`, `docs/handbook/03-configuration.md` and `docs/handbook/11-github.md` for verified workspace eligibility, installation-wide coverage across eligible repositories (with per-target token scope), inert old overrides, independent correction authority, start timing and operator review of workspace membership and installations before enabling/upgrading.
- [ ] T026 [P] Run the focused and full pytest suites and `sam validate --lint` per `specs/007-use-github-app-access/quickstart.md` against `Pipfile` and `template.yaml`; confirm unchanged document publishing and absence of runtime legacy-list references, new grants or persistence infrastructure.
- [ ] T027 Run the isolated Slack/AgentCore staging matrix in `specs/007-use-github-app-access/quickstart.md` with existing App grants and harmless fixtures. Record sanitized outcome counts, milestone order and thread/issue/PR references in `specs/007-use-github-app-access/validation.md`, distinguishing staging from fakes. Require fresh success without lists and with contradictory overrides, two observed start surfaces, one open unmerged PR per fresh success, zero bypasses and zero false completions. Clean up disposable artifacts and disable the test workflow without merging for validation.

## Dependencies & Execution Order

- **Completion graph**: Setup → Foundational → US1 → US2 → Polish and staging evidence. US2 integration depends on US1's exact-target transport, saved target and start checkpoint; its negative cases are independently verifiable once those seams exist.
- **Foundation**: T002 and T003 can run together; after writing both test sets, T004 and T005 can run together. Finish both before the story work.
- **US1**: Start T006–T008 together after the foundation. Then T009 → T010 → T011 → T012 → T013 → T014 → T015. Verify the positive story with the contract and replay tests before treating it as complete.
- **US2**: Start T016–T018 together after US1. Then T019 and T020 can run together; finish both before T021 → T022 → T023 → T024. Run the negative contract checks independently of a successful fresh run.
- **Polish**: T025 and T026 can run together after both stories; finish both before T027.

## Parallel Example: User Story 1

- Assign T006 (App transport and publisher tests), T007 (entry and whole-way acceptance tests), and T008 (journal and Slack notice tests) to separate implementers in the test batch.

## Parallel Example: User Story 2

- Assign T016 (admission and transport contract), T017 (principal and reviewer authorization), and T018 (worker and publication denials) to separate implementers in the test batch. Then split T019 (transport classification) and T020 (review authorization) before integrating their call sites.

## Implementation Strategy

1. **MVP first**: Complete Setup, Foundation and US1; demo a fresh successful run using fakes, with both start surfaces and one open, unmerged PR. Do not roll out the expanded eligibility yet.
2. **Incremental safeguards**: Complete US2 and re-run both contracts. Confirm that access denials and other blockers preserve already confirmed work without progressing it or reporting success.
3. **Release gate**: Finish operator guidance and local checks, then record disposable staging evidence for SC-001–SC-003. Review workspace membership and App installation coverage before updating any enabled deployment.
