---
description: "Dependency-ordered implementation tasks for Make sdd-implement a Skill"
---

# Tasks: Make sdd-implement a Skill

**Input**: `specs/008-sdd-implement-skill/`: [plan](plan.md), [specification](spec.md), [research](research.md), [data model](data-model.md), [contract](contracts/skill-and-tools.md), [quickstart](quickstart.md)

**Tests**: Required by the specification (SC-001 to SC-008). In each story, write the tests first and see the new ones fail.

**Organization**: One phase for each user story. Paths are relative to the repository root. `[P]` marks a task that touches different files from the others in its batch and does not wait for them.

**Order**: Stories 6, 4, and 5 come before story 1, although story 5 has a lower priority. They change the workflow behind the old entrance, which keeps working until T025 replaces it. If story 1 came first, there would be a time with no way to resume stopped work.

**Rules for every task**

- The full unit suite passes at the end of each phase.
- When an existing expected result is changed or a test is removed, add a row to `specs/008-sdd-implement-skill/validation.md` with the test, what changed, why, and the requirement. If there is no requirement to name, the change is a mistake: fix the code instead.
- No test is skipped or weakened to get a pass.
- A push of code to the feature branch deploys a stack of its own. The live agent changes only with the merge to `main`.

## Phase 1: Setup

- [X] T001 Install the Python 3.14 environment from `Pipfile`, run `pipenv run test-unit`, and create `specs/008-sdd-implement-skill/validation.md` with the result, the commit it was run on, and an empty table of changed tests (test, change, reason, requirement). Expected baseline: 2,596 passed, 9 skipped. If it differs, record the difference before going on.

## Phase 2: Foundational (blocks all stories)

**Goal**: The workflow can be called with separate values, while every message still behaves as it does today.

- [X] T002 In `src/common/common/spec_implementation/start.py`, make `Workflow.request(request, requester)` and a new `Workflow.resume(request, requester)` the entrances that do the work. `resume` takes over the resume half of `confirm`. Reduce `Workflow.handle` to parsing the text and calling them. The `asked` log event moves into `request` and `resume`. No outcome changes.
- [X] T003 Add helpers to `tests/unit/spec_implementation/conftest.py` that request, and resume, the standard issue with separate values. Replace `workflow.handle(...)` with them in `test_direct_execution.py`, `test_takeover.py`, `test_github_transport.py`, `test_delivery_contract.py`, `test_delivery_replay.py`, `test_logs.py`, `test_wakeup_contract.py`, `test_notice_contract.py`, `test_checks_contract.py`, `test_entry_contract.py`, `test_start_scenarios.py`, `test_whole_way.py`, and the fixtures of `conftest.py` in the same directory. Change only the call, never an expected result. Leave calls that send the override sentence for T010 and T013, and tests of the message format itself for T032.

**Checkpoint**: Full suite passes with no expected result changed.

## Phase 3: User Story 6 — Find the spec from what is already recorded (P1)

**Goal**: Any one of the four sources in FR-012 is enough, and any disagreement stops the request.

**Independent Test**: With the fake GitHub, request one issue for each source where only that source names the spec, then one whose sources disagree.

### Tests

- [X] T004 [P] [US6] In `tests/unit/spec_implementation/test_start_scenarios.py`, and in the fake GitHub in `conftest.py` beside it, cover:
  - each of the four sources alone, and all four in agreement;
  - each pair of sources in conflict, where the reply names both specs;
  - one spec tied to two issues;
  - a `spec/` or `plan/` pull request that changed two spec directories;
  - pull requests that are ignored: open, closed without merging, from a fork, into another branch, or from another kind of branch;
  - a catalog file that is missing, malformed, or names no issue, and one that GitHub could not give;
  - no source at all;
  - the number of GitHub reads, which grows by no more than one for each spec and two for each qualifying pull request.
- [X] T005 [P] [US6] In `tests/unit/spec_implementation/test_github_transport.py`, cover reading the changed files of a pull request: several pages, a renamed file (both paths count), an unreadable answer, and an incomplete list, which must not be taken as complete.

### Implementation

- [X] T006 [US6] Add `pull_files(number)` to `src/common/common/spec_implementation/github.py`, using the existing paged read. It raises `Unavailable` when the list may be incomplete.
- [X] T007 [US6] In `_resolve` in `src/common/common/spec_implementation/resolve.py`, read `serverlessops.io/spec-issue` from each `specs/<name>/catalog-info.yaml` at the pinned commit of `main`, and use it in both directions like the `Related Issue` line. Parse with `yaml.safe_load`. A file that cannot be understood names no issue. The agent's image already has PyYAML from `Pipfile`. Do not add it to `src/common/setup.py`: that would put it in every Lambda function, and none of them loads this module.
- [X] T008 [US6] In `_resolve` in `src/common/common/spec_implementation/resolve.py`, collect the issue's linked pull requests before the spec is decided, and add the spec directories changed by the merged ones that qualify under FR-012 source 4. Use the same collected pull requests for the Plan check, so that nothing is read twice.
- [X] T009 [US6] Update the messages for no spec and for a conflict in `src/common/common/spec_implementation/wording.py`. The first lists the four ways a spec can be found. The second names every spec in conflict and which source named it.

**Checkpoint**: Story 6 passes. An issue matched today is matched to the same spec.

## Phase 4: User Story 4 — Never build without a merged Plan (P1)

**Goal**: An unverified Plan is refused, and nothing can get past it.

**Independent Test**: Request a spec whose Plan pull request is open, one with no `tasks.md` on `main`, one with neither, and one GitHub cannot read. Each is refused and stores nothing, also after "proceed anyway".

### Tests

- [X] T010 [US4] In `tests/unit/spec_implementation/test_entry_contract.py`, turn the override cases into refusals, and cover:
  - which check failed, and a check that could not be made, worded apart;
  - no run stored, no write to GitHub, and nothing due;
  - the old override sentence starts nothing;
  - the same request is accepted once the Plan is merged.

### Implementation

- [X] T011 [US4] In `src/common/common/spec_implementation/start.py`, refuse when the Plan is not verified, before any run is stored, and repeat the check in `resume` for stopped work. In `src/common/common/spec_implementation/state.py`, remove the fields `Run.override_decision` and `Run.warning_revision`, and `OVERRIDE`; keep `Run.plan_evidence`. All are as defined in [data-model.md](data-model.md). Write nothing for work approved under the old rule: there is none.
- [X] T012 [US4] In `src/common/common/spec_implementation/wording.py`, replace the override question with the refusal: what is missing or could not be checked, and to ask again once the Plan is merged. Remove `override_phrase` and every text about going on with an unverified Plan, including those in the issue comment and the pull request. Correct the docstring in `src/common/common/spec_implementation/evidence.py`.
- [X] T013 [US4] Remove `OVERRIDE_FORM` from `src/common/common/spec_implementation/resolve.py`, and `OVERRIDE` from `tests/unit/spec_implementation/conftest.py` and from every test that still uses it.

**Checkpoint**: Story 4 passes (SC-006). `grep -rniE "despite the unverified|override_decision|override_phrase" src` finds nothing.

## Phase 5: User Story 5 — Resume stopped work with a plain yes (P2), workflow side

**Goal**: The workflow itself knows what it asked, whom it asked, and what it showed them. The model's part comes with T023 to T025.

**Independent Test**: Call `resume` as the original requester, as someone else, after a change, and with nothing waiting. Only the first resumes.

### Tests

- [X] T014 [P] [US5] In `tests/unit/spec_implementation/test_state.py`, cover the waiting record: written, listed for one person only, removed, and ignored and removed when its run no longer waits for that person.
- [X] T015 [P] [US5] In `tests/unit/spec_implementation/test_entry_contract.py`, `test_checks_contract.py`, and `test_start_scenarios.py` beside it, cover `resume` for both kinds of question: accepted; wrong person; nothing waiting; work changed, which asks again and is accepted after that; a paused pull request with a different head; a second yes, which starts nothing more and does not suggest that the first was lost; and stopped work that is no longer the workflow's own or has diverged, which is reported as today.

### Implementation

- [X] T016 [US5] In `src/common/common/spec_implementation/state.py`, add the waiting record with `Waiting record.pk`, `Waiting record.sk`, `Waiting record.repository`, `Waiting record.issue_number`, `Waiting record.spec_dir`, `Waiting record.kind`, and `Waiting record.reply_context`, and methods to write, list for a principal, and remove it. All fields are defined in [data-model.md](data-model.md). Use only the table's existing keys and get, put, delete, and query.
- [X] T017 [US5] In `src/common/common/spec_implementation/start.py` and `src/common/common/spec_implementation/watch.py`, write the record when a run starts waiting, and remove it when the run stops waiting. In `resume`, make the checks in the [contract](contracts/skill-and-tools.md), using `Run.resume_decision`, `Run.duplicate_artifacts`, and `Run.watch.paused.head` from [data-model.md](data-model.md).
- [X] T018 [US5] In `src/common/common/spec_implementation/wording.py`, ask about resuming with no exact sentence, and say when nothing is waiting and when something has changed. Until T025, the text parser still accepts the old sentence.

**Checkpoint**: Workflow side of story 5 passes.

## Phase 6: User Story 1 — Ask for work in my own words (P1) 🎯

**Goal**: The model reads every message and calls the workflow through the skill. This is the MVP: the message that failed now works.

**Independent Test**: With the scripted model, send each form in story 1's scenarios 1 to 3 and 5, and see one queued run for the intended issue. With a question, see none.

### Tests

- [X] T019 [P] [US1] In `tests/unit/test_skills.py`, cover the two kinds of skill: an action skill needs no `session.yaml`; it does not turn on the session guidance or tools; a session skill with a missing file still stops the agent from starting; an unknown `metadata.kind` stops it too.
- [X] T020 [P] [US1] Create `tests/unit/spec_implementation/test_own_words.py`: a full link, one with no `https://`, a labelled Slack link (destination counts, label does not), `<owner>/<repo>#<number>`, and "issue 5 in <owner>/<repo>"; repository and number given in different messages by the same person; an owner left out, which must be the deployment's own; another number or repository; a longer number or name that contains the right one; and words from another person. An earlier message of the sender's own counts.
- [X] T021 [P] [US1] Rewrite `tests/unit/spec_implementation/test_route.py` against the tools, with the real SDK and the scripted model. Keep every safeguard it has now, and cover each row of the two tables in the [contract](contracts/skill-and-tools.md), including:
  - an unverified sender, where nothing is read;
  - a second hand-over in one message;
  - the workflow's text as the whole reply, also when the model then says something else, or the model or saving the conversation fails;
  - work that waits for another person's answer;
  - the same message processed twice, which gives one run, both for a request and for a yes;
  - a run that is due, which still sends the wake-up;
  - the wake-up itself, which stays apart from conversations;
  - no message text in the logs.

### Implementation

- [X] T022 [P] [US1] Create `src/common/common/spec_implementation/own_words.py`, which says whether an owner, repository, and issue number occur in a list of one person's messages, by the rule in [research.md](research.md), section 2. It never decides whether a message is a request.
- [X] T023 [P] [US1] Create `src/agent/skills/sdd-implement/SKILL.md` with `metadata.kind: action`, saying what the [contract](contracts/skill-and-tools.md) lists under "The skill". In `src/agent/loader.py`, return action skills apart from session skills. Update `src/agent/skills/README.md`.
- [X] T024 [US1] Create `src/agent/implementing.py` with `start_implementation` and `resume_implementation` for one message, as in the [contract](contracts/skill-and-tools.md). Validate `Target issue.owner`, `Target issue.repo`, and `Target issue.issue_number`, and keep `Sender's own words.principal` and `Sender's own words.said` in the conversation's state, all as defined in [data-model.md](data-model.md). Take the sender only from the signed assertion. Provide the text that tells the model what is waiting for this sender.
- [X] T025 [US1] **The switch, in one commit.** In `src/agent/main.py` and `src/agent/prompt.py`, offer the skill and its tools only when the workflow is on, add the waiting text, and return the workflow's fixed reply as the whole reply, also when saving the conversation then fails. In `src/agent/implementation.py`, remove `route()`'s handling of requests and its call from `invoke`, and keep the wiring, signed wake-up, and nudge. In `src/common/common/spec_implementation/start.py`, remove `Workflow.handle`.
- [X] T026 [US1] In `src/agent/persona.md`, rewrite "Implementing a spec in a repository" and "How development work is done": use the skill for a request, never claim work was queued unless a tool said so, and say plainly that it cannot be done when the skill is not offered. Update the pinned phrases in `tests/unit/test_prompt.py`, and the persona cases in `tests/unit/spec_implementation/test_route.py`.
- [X] T027 [US1] In `tests/unit/test_main.py`, cover that the skill and tools are absent when the workflow is off, that no session tools appear because of this skill, and that a conversation with nothing to do with implementing answers as before.

**Checkpoint**: Full suite passes. The failing message from the report queues `ServerlessOpsIO/agent-hldie` issue 5 with the scripted model.

## Phase 7: User Story 2 — Be asked when it is unclear (P2)

**Goal**: The agent asks a specific question and starts nothing.

**Independent Test**: Story 2's five scenarios, first with the scripted model and then with the real one.

- [X] T028 [P] [US2] Create `data/requests/clear.yaml` with at least 20 clear requests. The first is the exact message from the report. Include every form accepted before this feature (take them from `tests/unit/spec_implementation/test_issue_candidates.py`), ordinary sentences, an answer to the agent's question, "OK, implement it" after the sender named one issue, one that leaves out the owner, and a reply in the agent's thread that does not mention it. Each names the expected owner, repository, and number.
- [X] T029 [P] [US2] Create `data/requests/not-requests.yaml` with at least 15 messages that must start nothing, covering every kind in SC-003, "do the one Ana linked", a label that differs from its destination, "implement it" after the sender discussed two issues, a plain "yes" while two questions are waiting, a request with a condition, one with an instruction the workflow cannot follow, and conditional or unclear answers about resuming. If a kind needs earlier messages or a waiting question, the case holds them.
- [X] T030 [US2] Create `scripts/play_requests.py`. It runs the real agent code with the configured model and a stand-in workflow that only records calls. It takes `--runs`, runs cases several at once, prints each miss and the slowest reply, and fails if there is any miss. It also fails a case where the reply claims work started without a call. It cannot reach GitHub, DynamoDB, or Slack. Add a `play-requests` entry to `Pipfile`, and tests in `tests/unit/test_play_requests.py` with the scripted model.
- [X] T031 [US2] In `tests/unit/spec_implementation/test_route.py`, cover asking and then answering: "implement something in <repo>", the agent asks, "5" from the same person starts issue 5, and "5" from another person does not. Also cover a plain yes after the agent offered to implement the whole issue.

**Checkpoint**: Both sets are complete, and the script is tested without the real model.

## Phase 8: User Story 3 — Keep everything after the request as it is (P1)

**Goal**: Show that nothing else changed, and remove what is no longer used.

**Independent Test**: The table in `validation.md` accounts for every difference from the baseline.

- [X] T032 [US3] Remove what nothing uses from `src/common/common/spec_implementation/resolve.py` (`parse`, `confirmation`, `is_request`, and their patterns) and `src/common/common/spec_implementation/wording.py` (`PHRASE`, `USAGE`, `again`, `resume_phrase`, and the missing and ambiguous issue texts). Notices that say "ask again" say so in plain words; only their wording changes. Keep the hidden `sdd-implement` marker in `src/common/common/spec_implementation/journal.py`, because comments already on GitHub carry it. Remove `tests/unit/spec_implementation/test_issue_candidates.py` once T020 and T028 hold its cases, and update `test_wording.py` beside it.
- [X] T033 [US3] Compare all of `tests/unit` with the baseline commit, and complete the table in `specs/008-sdd-implement-skill/validation.md`. Every removed test and changed expected result has a row and a requirement (SC-004).
- [ ] T034 [US3] Match every existing spec here and in `agent-hldie` to its recorded issue as in part 3 of [quickstart.md](quickstart.md), and record the time each takes. Record the result in `specs/008-sdd-implement-skill/validation.md`. Issue 5 of `agent-hldie` must give `specs/002-hld-session` (SC-007).

**Checkpoint**: Full suite passes, and nothing is unexplained.

## Phase 9: Polish and Release

- [ ] T035 [P] Update `docs/handbook/08-slack-app.md` (assigning work), `01-features.md`, `03-configuration.md`, `04-architecture.md`, and `10-guided-sessions.md` in the same directory: ask in your own words, no Plan means no work, resume with a plain yes, and the two kinds of skill.
- [ ] T036 [P] Update `src/common/common/spec_implementation/README.md` and the docstring in `src/common/common/spec_implementation/__init__.py`. Add a note to `specs/002-speckit-implementation/contracts/sdd-implement.md` and `specs/004-github-issue-link-handling/contracts/slack-work-request.md` that spec 008 replaces the parts named in FR-011 and FR-013.
- [ ] T037 Search `src/` and `docs/handbook/` for the old formats and sentences: `Please work on`, `despite the unverified`, `Resume the existing`. None may remain (FR-013).
- [ ] T038 Run `pipenv run test-unit` and `sam validate --lint`, and record the results in `specs/008-sdd-implement-skill/validation.md`. `template.yaml` must be unchanged.
- [ ] T039 Run `pipenv run play-requests --runs 3` with the deployed model, and record the result in `specs/008-sdd-implement-skill/validation.md` (SC-001 to SC-003), with the slowest reply. Added to the slowest match from T034, it must be at most 60 seconds (SC-008). **Needs an Anthropic API key.** Any miss is fixed in the skill or persona, and the whole set is run again.
- [ ] T040 Push the feature branch, and see its build and its own stack's deployment pass. Give the owner the results in `specs/008-sdd-implement-skill/validation.md`. The owner decides when to merge.
- [ ] T041 Straight after the merge to `main` is deployed, and with the owner, do the live checks in part 4 of [quickstart.md](quickstart.md): the message that failed, and a refused Plan. This starts real work on `agent-hldie`. If a check fails, revert the merge or fix it at once. Record the results, and how long the first reply takes, in `specs/008-sdd-implement-skill/validation.md` (SC-005, SC-008).

## Requirements Covered

| Requirement | Tasks |
|---|---|
| FR-001, FR-003 | T019, T021, T023, T025 to T028 |
| FR-002, FR-006 | T020, T022, T023, T028, T029 |
| FR-004, FR-005 | T021, T023, T026, T029 to T031 |
| FR-007 | T020 to T022, T024, T029, T031 |
| FR-008 | T002, T021, T024 |
| FR-009 | T003, T021, T033 |
| FR-010 | T021, T025, T026, T030 |
| FR-011 | T010 to T013 |
| FR-012 | T004 to T009, T034 |
| FR-013 | T013, T032, T035 to T037 |
| FR-014 | T014 to T018, T021, T024, T029 |
| SC-001, SC-002, SC-003 | T028 to T030, T039 |
| SC-004 | T001, T033, T038 |
| SC-005 | T041 |
| SC-006 | T010, T011, T041 |
| SC-007 | T034 |
| SC-008 | T004, T030, T034, T039, T041 |

## Dependencies & Execution Order

- **Phases**: 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9. Phases 3, 4, and 5 all change `start.py`, `wording.py`, or their tests, so they are done in turn.
- **Story 6**: T006 → T007 → T008 → T009. T006 also needs T005.
- **Story 4**: T011 → T012 → T013. T011 needs the linked pull requests from T008.
- **Story 5**: T016 → T017 → T018. T017 needs the Plan refusal from T011.
- **Story 1**: T022 and T023 → T024 → T025 → T026 → T027. T025 needs all of phases 3 to 5.
- **Story 2**: T028 and T029 → T030. T031 needs T025.
- **Story 3**: T032 needs T020, T025, and T028. T033 needs T032. T034 needs T008.
- **Release**: T035 and T036 → T037 → T038 → T039 → T040 → T041.

## Parallel Examples

| Story | Together |
|---|---|
| 6 | T004 and T005 |
| 5 | T014 and T015 |
| 1 | T019, T020, and T021; then T022 and T023 |
| 2 | T028 and T029 |
| Release | T035 and T036 |

Stories 3 and 4 have no parallel tasks.

## Implementation Strategy

1. **MVP**: Phases 1 to 6. The message that failed works, against fakes. It is not merged at this point.
2. **Confidence**: Phases 7 and 8 measure how well the agent understands people, and account for every changed test.
3. **Release**: Phase 9, as one release. T039 to T041 need the owner: a key, the merge, and a live request.
