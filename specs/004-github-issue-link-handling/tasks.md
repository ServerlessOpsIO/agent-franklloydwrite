---
description: "Implementation tasks for GitHub Issue Link Handling"
---

# Tasks: GitHub Issue Link Handling

**Feature Branch**: `bug/004-github-issue-link-handling`  
**Input**: Design documents in `specs/004-github-issue-link-handling/`  
**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [Slack work-request contract](contracts/slack-work-request.md), [quickstart.md](quickstart.md)  
**Tests**: US1 includes the acceptance and regression checks in SC-001–SC-006 and the quickstart. Use existing pytest fakes before the Slack sandbox smoke test.

**Format**: `- [ ] Tnnn [P?] [US1?] Action with repository-relative path`. `[P]` denotes a task that can run alongside a listed peer after shared prerequisites; only story tasks carry `[US1]`.

## Phase 1: Setup

**Purpose**: Prepare the existing test environment without adding infrastructure or dependencies.

- [X] T001 Set up the existing Python 3.14 Pipenv dev environment from `Pipfile` and establish the pre-change focused pytest baseline using section 1 of `specs/004-github-issue-link-handling/quickstart.md`; record any baseline failures separately.

## Phase 2: Foundational (Blocks US1)

**Purpose**: Make acceptance assertions observable through shared fixtures without changing production behavior.

- [X] T002 Prepare the shared fake-GitHub and workflow fixtures in `tests/unit/spec_implementation/conftest.py` and `tests/unit/support/fake_github.py`: reuse existing request/run/write/launch tracking, extending it only where needed for ordered App setup, targeted issue GET, and pair-discovery calls; support deliberate status/header, no-response, and payload outcomes without live credentials. Keep existing fixture defaults intact.

**Checkpoint**: Focused tests run locally, and fixtures can distinguish selection, preflight, and downstream effects.

## Phase 3: User Story 1 — Assign work from Slack using a GitHub issue (P1, MVP)

**Goal**: A verified current Slack request selects exactly one issue from its authored body and starts no work unless the issue opens and all existing workflow gates pass.

**Independent test**: In a disposable approved repository, use fresh accessible issue/spec pairs and send separate `Please work on …` messages for the five patterns in [spec.md](spec.md), including literal and entity wrappers and conflicting labels. Verify the intended issue on the first request. Exercise mixed/spec-only, missing, multiple, duplicate URL variants, and ignored Slack content; assert zero lookups and starts where selection is absent or ambiguous, and body/issue precedence in mixed cases. Use fake GitHub to verify neutral vs. retry replies and zero starts for a unique issue that cannot open.

### Acceptance and regression tests (write first)

- [X] T003 [P] [US1] Add parser cases in `tests/unit/spec_implementation/test_issue_candidates.py` for both leading introducers, the five supported forms, label opacity for invalid destinations, punctuation (including all FR-004 shorthand boundary examples), malformed authority/path/slug/number, and normalization across slash/query/fragment/case/shorthand; assert that URL interiors and spec paths do not produce candidates (FR-001–FR-006, FR-008).
- [X] T004 [P] [US1] Add signed Slack contract cases in `tests/unit/spec_implementation/test_route.py` for the five forms and wrappers, conflicting labels, duplicate identity variants, both assignment introducers, and signed-body selection over prompt or earlier context. Assert a missing signed body, unsigned/unmapped callers, and ordinary conversation cannot assign from the prompt. Keep confirmation regressions; replace old spec-success expectations (SC-001, SC-002, SC-005, SC-006; `specs/004-github-issue-link-handling/contracts/slack-work-request.md`).
- [X] T005 [P] [US1] Add representative preview, attachment, forward, and share fixtures in `tests/unit/handlers/ReceiveSlackEvent/test_function.py` and `tests/unit/handlers/AnswerSlackMessage/test_function.py`; for each, assert issue-free authored text stays issue-free and a different authored issue is preserved, with only current mention-stripped commentary in `origin.said`. Check the agent payload boundary in `tests/unit/common/test_agentcore.py` (SC-006).
- [X] T006 [P] [US1] Add missing, spec-only (plain path and legacy syntax), invalid destination, mixed spec/issue, distinct-issue (including one that would be refused), and unapproved-repo cases in `tests/unit/spec_implementation/test_entry_contract.py`. Assert zero App/GitHub calls and no run, write, or launch on rejections; assert only the selected issue's actual spec is used in the mixed case. Move existing direct-spec assignment successes to issue requests or explicit confirmation coverage (SC-002, SC-003).
- [X] T007 [P] [US1] Add temporary-evidence tests for explicit 5xx (including no `Retry-After`) and rate limiting vs. ordinary refusal, deadline, and no-response timeout across issue GET and App installation/token setup in `tests/unit/test_github_app.py` and `tests/unit/spec_implementation/test_github_transport.py`. Assert sanitized failure metadata and unchanged behavior for existing consumers.
- [X] T008 [P] [US1] Add workflow ordering and failure scenarios in `tests/unit/spec_implementation/test_start_scenarios.py`: one authorized targeted issue read before broad discovery; neutral failures for 404, ordinary 403, no response, malformed or mismatched objects, PRs, and a selected issue absent during subsequent resolution; retry advice only on explicit temporary responses, including setup. Assert no downstream reads after failed preflight, no automatic retries, and no run, write, or runner launch even after a scheduler tick. Convert `SPEC_REQUEST` success fixtures to issue requests or explicit internal `Request`/confirmation tests, preserving pinned-main, pairing, consent, duplicate and dispatch checks (SC-004).

**Required fixture assertions**:

- T003: Pair a valid bare issue URL followed by a sentence-ending period (`/issues/42.`) with a malformed path (`/issues/42.extra`); assert that only the first selects issue 42. T009 implements these boundaries as defined in the request-body contract.
- T004 and T005: For each preview, attachment, forward, and share fixture, check `origin.said` and assert both signed-route outcomes: zero work starts when the authored body has no issue, and selection of only the authored issue with no choose-one reply when it names a different accessible issue.
- T004 and T007: Capture logs at the Slack assignment, App setup, and issue GET boundaries using recognizable markers in raw fixture Slack bodies and raw GitHub errors. Assert that neither the raw inputs nor their markers appear in emitted logs. T019 checks these assertions in final validation and records only sanitized evidence.
- T008: Pair a valid non-PR issue fixture with one missing `id` but retaining the matching `number`; assert the latter gives the neutral could-not-open reply and has no downstream discovery or work effects. T014 enforces the minimum payload in `data-model.md`: positive integer `id`, positive integer `number` matching the request, and not a PR.

**Test-first checkpoint**: Run the new cases using the focused suite in the quickstart and confirm new behavioral assertions expose the old behavior before changing production code.

### Implementation

- [X] T009 [P] [US1] In `src/common/common/spec_implementation/resolve.py`, expose a shared leading intent check for `Please work on` and `sdd-implement` and extract distinct candidates from the remainder of the body. Implement [data-model.md](data-model.md) fields `Slack work request.recognized assignment introducer`, `Reference span.Body span`, `Reference span.representation`, `Reference span.destination for links`, `Reference span.display text if present`, `Issue candidate.Owner`, `Issue candidate.repository`, `Issue candidate.positive integer issue number`, and `Issue candidate.canonical comparison key`. Consume whole link tokens first, then bare URLs and standalone shorthand; follow the contract's exact URL shape and existing slug bounds. Remove direct-spec assignment parsing, without changing the internal spec `Request` or override/resume grammar.
- [X] T010 [P] [US1] Preserve provenance for [data-model.md](data-model.md) field `Slack work request.current authored body (said)` in `src/handlers/ReceiveSlackEvent/function.py` and `src/handlers/AnswerSlackMessage/function.py`: verify current authored commentary alone reaches `origin.said` before prompt assembly; correct structured share handling at ingress only if fixtures require it. Do not add schema fields or flatten nested Slack content.
- [X] T011 [P] [US1] In `src/common/common/github/app.py`, attach additive explicit temporary-response evidence to failures from installation and token setup when GitHub reports rate limiting or 5xx; keep existing failure reasons, no-response semantics, and callers intact. Carry only sanitized evidence, not raw payloads.
- [X] T012 [P] [US1] In `src/common/common/spec_implementation/wording.py`, provide issue-only missing-input guidance, choose-one guidance, and neutral could-not-open wording with retry advice only for the explicit temporary outcome; keep consent phrases and queue/start distinctions unchanged.
- [X] T013 [P] [US1] In `src/agent/implementation.py`, use the shared intent check and require a verified, non-null `said` before assignment; use unsigned/prompt text only to decide whether a fixed refusal is owed, never to authorize work. Enforce [data-model.md](data-model.md) fields `Slack work request.Verified requester and reply context` and `Slack work request.current authored body (said)` while preserving the existing workflow flag, requester mapping and confirmation routing (after T009 and T010).
- [X] T014 [P] [US1] In `src/common/common/spec_implementation/github.py`, propagate sanitized explicit temporary-response evidence through the repo-scoped read boundary from App setup or an issue GET. Implement the preflight result for [data-model.md](data-model.md) fields `Issue-open result.Selected candidate` and `Issue-open result.outcome` using only the existing `GitHub.issue(number)` read: confirm a readable matching non-PR issue, distinguish only explicit temporary GitHub responses, and never follow the submitted URL or retry automatically (after T011).
- [X] T015 [US1] In `src/common/common/spec_implementation/start.py`, branch on zero, one, or multiple distinct candidates before approval or GitHub access. Missing and ambiguous inputs get guidance with no pending state; unapproved inputs get the existing refusal without reads. For a unique approved candidate, invoke the targeted read, use the outcome-specific reply, and return before pair discovery or persistence if it cannot open (after T009, T012, T014).
- [X] T016 [US1] In `src/common/common/spec_implementation/resolve.py` and `src/common/common/spec_implementation/start.py`, keep the issue-selected path fail-closed if the opened issue cannot be established in subsequent discovery, without a second issue probe or a claim of nonexistence; preserve later non-issue blockers. Preserve [data-model.md](data-model.md) fields `Resolved target and run (existing).RelatedIssue`, `Resolved target and run (existing).RepositorySpec`, and `Resolved target and run (existing).Run`: explicit nonconflicting pairing on pinned `main`, unchanged run key, plan and ownership checks, separate override/resume consent and scheduled-only dispatch (after T015).

**Checkpoint**: US1 passes the focused suites and is independently demonstrable without completing issue implementation.

## Phase 4: Polish & Cross-Cutting Concerns

- [X] T017 [P] Update live guidance in `src/agent/persona.md` and `src/common/common/spec_implementation/README.md` to teach issue-only assignment with both introducers, existing restrictions, and separate override/resume consent; point to `specs/004-github-issue-link-handling/contracts/slack-work-request.md` as superseding only feature 002's new-assignment forms. Leave historical specs unchanged.
- [X] T018 [P] Update `docs/handbook/08-slack-app.md` with user-facing examples of assigning one issue, what a labeled link selects, and the choose-one/missing-issue guidance; distinguish queueing from an actual start.
- [X] T019 Run the focused and full unit suites and the eligible disposable Slack smoke cases from `specs/004-github-issue-link-handling/quickstart.md`. Record sanitized SC-001–SC-006 pass/fail evidence or not-run status for unavailable live cases in `specs/004-github-issue-link-handling/validation.md`; confirm no new packages, scopes, schema, or runner behavior.

## Dependencies & Execution Order

- **Phase graph**: Setup → Foundation → US1 acceptance tests → US1 implementation → Polish → final validation. US1 is the only story; there are no inter-story dependencies.
- **Test batch**: After T002, T003–T008 can run concurrently in disjoint test files. Establish the test-first checkpoint before the implementation batch.
- **Implementation graph**: T009–T012 can start together. T009 + T010 → T013. T011 → T014. T009 + T012 + T014 → T015 → T016. US1's checkpoint needs both T013 and T016.
- **Polish**: T017 and T018 can run concurrently after US1. T019 follows both.

### Parallel Example: User Story 1

After T002, one worker can write candidate tests (T003), another can exercise signed-route behavior (T004), and another can cover Slack provenance (T005); entry, transport and start suites (T006–T008) are separate files too. After the test-first checkpoint, split parser, provenance, App transport and wording among four workers (T009–T012). Integrate only once the listed prerequisites for each consuming task are ready.

## Implementation Strategy

**MVP first**: Deliver Setup, Foundation, and all of US1 together. Do not ship a parser-only slice: body provenance, ambiguity rejection, issue-open preflight, and unchanged consent are part of the same acceptance boundary. Validate the five inputs and the no-start cases before release.

**Incremental delivery**: Establish observable test fixtures, land independently testable parser, provenance, and transport changes, then integrate selection and workflow gating. Finish the live guidance and quickstart validation before closing the fix.
