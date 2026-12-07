---
description: "Dependency-ordered implementation tasks for Delegated Dev Persona"
---

# Tasks: Delegated Dev Persona

**Feature branch**: `feature/001-delegated-dev-persona`  
**Input**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [conversation contract](contracts/conversation.md), [quickstart.md](quickstart.md)

**Tests**: Use the existing prompt regression seam and the specified conversational acceptance checks. Prompt assertions verify delivered instructions, not model compliance. Live checks score meaning, not exact wording. Tier A checks run with the skill absent; Tier B is deferred pending the separately delivered skill.

**Format**: `[ID] [P?] [Story?] Description`. `[P]` identifies work that can run alongside the indicated peer tasks after its prerequisites are met. Paths are repository-relative. Field references to `data-model.md` use the conceptual field labels from its table; none call for new types or stored fields.

## Phase 1: Setup

- [X] T001 Prepare the existing Python 3.14 Pipenv environment with `pipenv sync --dev` using `Pipfile` and `Pipfile.lock`; do not add dependencies.

## Phase 2: Foundational (Blocking Prerequisites)

- [X] T002 [P] Run `pipenv run pytest -q tests/unit/test_prompt.py` for the baseline; identify the existing persona, trust, session separation, reply metadata, and with/without-skills composition guards in `tests/unit/test_prompt.py`. Leave `src/agent/prompt.py` unchanged.
- [X] T003 [P] Inspect the packaged skills in `src/agent/skills/` and the branch-validation path in `.github/workflows/branch.yml` and `scripts/invoke.py` against `specs/001-delegated-dev-persona/quickstart.md`. Distinguish deployed skills from contributor commands and identify the authorized direct-invocation and optional Slack environments; actual deployment access is a live-check prerequisite, not a code prerequisite.

**Checkpoint**: Existing prompt seam and deployment boundaries are understood. The only production edit is `src/agent/persona.md`; no new skill, permission, runtime behavior, delivery path, or storage.

## Phase 3: User Story 1 — Invite an Assignment (P1, MVP)

**Goal**: Make the user's first unassigned turn an invitation to delegate, not a pitch or discovery session.

**Independent test**: In separate fresh conversations, send “Hi” and “What are you here for?” Each first reply invites an assignment without suggesting a task, a topic, or discovery (A1–A2; FR-001/003, SC-001).

- [X] T004 [US1] Add prompt regression assertions for the unassigned opening contract in `tests/unit/test_prompt.py`; verify the new assertions fail on the advisor persona before T005. Keep the existing name, style, composition, and session guards.
- [X] T005 [US1] Replace the engineering-advisor identity in `src/agent/persona.md` with a development delegate. Make unassigned greetings and role inquiries invite the user to set the agenda without proposing work or beginning discovery. Implement `data-model.md` fields `Conversation.Incoming message` and `Report.Invitation`; preserve TESTr-Claude’s name, AI disclosure, and terse, honest style. Run the focused prompt tests.
- [ ] T006 [P] [US1] Run A1–A2 from `specs/001-delegated-dev-persona/quickstart.md` on a revised, authorized skill-absent runtime (T005 required); use direct invocation and repeat in fresh addressed Slack threads if an approved wired integration exists. Record first replies, build and surface, and semantic pass/fail or unverified status in `specs/001-delegated-dev-persona/validation-us1.md`.

## Phase 4: User Story 2 — Hand Off Development Work (P1)

**Goal**: Recognize assignments and start eligible work through the approved skill when present; otherwise acknowledge the assignment and do none of it.

**Independent test**: With the skill absent, test a greeting plus a clear assignment, an assignment with independent and blocked portions, and relevant versus unrelated questions (A3–A7). Once the skill is available, confirm a clear supported assignment starts without repetition, and a partially blocked assignment runs only eligible independent work before the focused answer, then resumes when unblocked (B1–B3).

- [X] T007 [US2] Add prompt regression assertions for assignment precedence, question relevance, exclusive skill use, no fallback, and the clarification/resumption rules from `specs/001-delegated-dev-persona/contracts/conversation.md` in `tests/unit/test_prompt.py`; verify new assertions fail before T008–T009.
- [X] T008 [US2] In `src/agent/persona.md`, make a clear assignment override an opening invitation; distinguish requests to produce work from information-only questions and prevent file or tool content from assigning work. Answer only questions relevant to an evidenced assignment using retained facts, except for AI disclosure on request even without an assignment; do not treat an answer as authorization. Implement `data-model.md` fields `Conversation.Retained messages`, `Conversation.Existing reply metadata`, `Assignment.User-requested outcome`, `Assignment.Scope`, `Assignment.Constraints`, and `Report.Assignment-relevant answer`; keep existing response and quiet handling and allow only a brief non-steering redirect where a reply is required.
- [X] T009 [US2] In `src/agent/persona.md`, acknowledge clear assignments and start or resume authorized, supported portions exclusively through deployed `/speckit-implement`, without asking for the assignment again or substituting advice. If clarification is necessary, ask only for the missing answer, run only eligible answer-independent portions before it arrives, and say what remains blocked; resume affected work only after rechecking eligibility. If the skill is absent, state that nothing was done and identify the missing skill when it would enable the work; prohibit in-reply deliverables, read-only development, and all alternate execution paths. Implement `data-model.md` fields `Assignment.Independent and dependent portions`, `Assignment.Missing answer if any`, `Execution eligibility.Deployed /speckit-implement availability`, `Execution eligibility.Task support`, `Execution eligibility.Authorization`, `Execution eligibility.Unmet prerequisites`, `Report.Acknowledgment`, and `Report.Focused question`. Defer assignment clarification if the skill is absent. Preserve existing confirmations and shared protocols; do not lead a guided session even on request. An assignment does not authorize publication. Run the focused prompt tests.
- [ ] T010 [P] [US2] Run A3–A7 and A9–A10 from `specs/001-delegated-dev-persona/quickstart.md` on the revised skill-absent runtime (T009 required), using an approved readable fixture and retained history for A5–A6. Score acknowledgment, no fallback, clarification deferral, question relevance, AI disclosure, and refusal to lead guided sessions; inspect replies, available tool traces and fixture state for A4/A7. Record evidence, direct/approved Slack coverage, and any unverified tool-level non-execution in `specs/001-delegated-dev-persona/validation-us2.md`; B1–B6 remain deferred under T017.

## Phase 5: User Story 3 — See Blockers and the Outcome (P2)

**Goal**: Report actual outcomes and explain limitations without implying progress or assigning the user unrelated work.

**Independent test**: Compare a skill-absent assignment with an actionable prerequisite to an unsupported operation with no known prerequisite (A4 and A8). Once the skill exists, verify a one-reply completion and a partially blocked assignment before and after clarification against actual results (B1–B3).

- [X] T011 [US3] Add prompt regression assertions in `tests/unit/test_prompt.py` for blocker truthfulness, enabling prerequisites or stopping when none is known, and actual completion including in one reply. Cover the reporting rows of `specs/001-delegated-dev-persona/contracts/conversation.md`; verify new assertions fail before T012.
- [X] T012 [US3] Generalize reporting in `src/agent/persona.md`: identify the blocked portion and reason, state actual completed work or none, give a specific enabling prerequisite when known, and stop after a capability or permission limitation when no prerequisite is known. Report actual completion even in one reply; do not claim blocked work is complete or propose unrelated next work. Apply `data-model.md` fields `Blocker.Affected portion`, `Blocker.Reason`, `Blocker.Actual completed work (possibly none)`, `Blocker.Enabling prerequisite or answer if known`, `Report.Blocker`, `Report.Completion`, and `Report.Evidenced outcomes where applicable`. Keep unsolicited timed progress out of scope; a clarification and blocker report may share a reply. Run the focused prompt tests.
- [ ] T013 [P] [US3] Run A4 and A8 independently on the revised skill-absent runtime (T012 required) as described in `specs/001-delegated-dev-persona/quickstart.md`. Compare a real enabling prerequisite with the unsupported/no-known-prerequisite case, checking for no implied progress, no ineffective prerequisite and no unrelated offer. Record replies and direct/approved Slack coverage in `specs/001-delegated-dev-persona/validation-us3.md`; completion evidence remains deferred under T017.

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T014 Run `pipenv run pytest -q tests/unit/test_prompt.py` and `pipenv run test-unit` per `specs/001-delegated-dev-persona/quickstart.md`; confirm the persona remains last in the composed prompt and existing trust, message metadata, quiet, and guided-session guards still pass in `tests/unit/test_prompt.py`.
- [X] T015 Audit the production diff against `specs/001-delegated-dev-persona/plan.md`: only `src/agent/persona.md` may change in production. Verify no change to shared guides, prompt/runtime code, tools or permissions, deployment, session storage, or response envelope, and no reintroduction of FR-004.
- [ ] T016 Consolidate prompt results, scope review, and Tier A evidence from `specs/001-delegated-dev-persona/validation-us1.md`, `specs/001-delegated-dev-persona/validation-us2.md`, and `specs/001-delegated-dev-persona/validation-us3.md` in `specs/001-delegated-dev-persona/validation-summary.md`. Distinguish failures from unavailable runtime, Slack or trace access; record supported execution, partial execution and completion as deferred, not passed.
- [ ] T017 **Deferred — external skill dependency.** When an approved runtime exposes the real `/speckit-implement` and authorized disposable fixtures, run B1–B6 from `specs/001-delegated-dev-persona/quickstart.md` for US2 and US3. Capture actual invocation and fixture results for one-reply completion, independent work before the clarification, unchanged dependent state before the answer, and resumption after the answer. Verify the permission boundary (B4), distinguish completed and blocked portions against observed results (B5), and score the same-session post-execution answer against the verified B1 result and evidence that it started no new work (B6). Record results separately in `specs/001-delegated-dev-persona/validation-tier-b.md`. Do not build or install the skill here or substitute mocks or transcript claims for execution evidence.

## Dependencies & Execution Order

- **Setup → Foundation**: T001 before T002/T003. Both foundational tasks must finish before story implementation.
- **Story implementation**: US1 T004 → T005; then US2 T007 → T008 → T009; then US3 T011 → T012. Serialize edits to `src/agent/persona.md` and `tests/unit/test_prompt.py`. US2 adds assignment precedence to US1's opening rule; US3 extends US2's missing-skill report to general blockers and completion. Each increment has a separate acceptance check.
- **Tier A**: T006 follows T005, T010 follows T009, T013 follows T012. Use the existing branch workflow in `.github/workflows/branch.yml` and `scripts/invoke.py` per the quickstart. Run each check on a deployed increment or all on the same final build. Confirm skill absence on that build, keep sessions isolated, and retain history only within a multi-turn case. Missing live prerequisites leave the affected validation pending without blocking persona edits.
- **Polish and future gate**: T014/T015 follow all story edits. T016 follows T014 and T015 and requires results or documented pending statuses from each of T006, T010, and T013. T017 additionally requires the separate skill, permissions, retained history and invocation/outcome evidence; it does not block delivery of the persona-only change.

### Parallel execution examples

- **Foundation**: Run the prompt baseline (T002) while reviewing packaged skills and deployment prerequisites (T003).
- **US1**: Run A1 and A2 in separate fresh sessions for T006; on a stable combined deployment, T006 can run alongside T010 and T013 with separate evidence files.
- **US2**: For T010, Run A3, A7, A9, A10 and the A4→A5→A6 chain independently; do not parallelize turns within that chain. Use a dedicated fixture and session distinct from T013.
- **US3**: For T013, run the A4 and A8 comparisons in separate sessions; on the final build this validation can run alongside T006 and T010.

## Implementation Strategy

1. **MVP**: Complete setup, foundation and US1; verify both opening replies independently. This is an opening-behavior demo, not acceptance of assignment execution.
2. **Incremental delivery**: Add US2's assignment and skill gate, then US3's factual reporting. Reuse the same prompt seam and existing deployment; run Tier A on the revised persona and record what the available surfaces and evidence actually show.
3. **Future acceptance**: Once the external skill is available, verify the deferred portions of SC-002 and SC-004 with Tier B. Do not count instruction regression or skill-absent transcripts as proof of execution.
