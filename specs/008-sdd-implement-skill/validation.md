# Validation: Make sdd-implement a Skill

What was checked, when, and what came of it. See [tasks.md](tasks.md) for the tasks and [quickstart.md](quickstart.md) for the steps.

## Baseline (T001)

| | |
|---|---|
| Commit | `4544ff0` on `main`, before any code of this feature |
| Command | The whole of `tests/unit`, with Python 3.14, split over four processes |
| Result | 2,596 passed, 9 skipped |

This is the expected baseline, with no difference.

## Changed tests (SC-004)

Every test that was removed, and every expected result that was changed. A test whose *call* changed and whose expected result did not is not listed.

| Test | Change | Reason | Requirement |
|---|---|---|---|
| `test_start_scenarios.py`: `test_a_check_that_could_not_be_read_is_unavailable_not_failed_and_not_passed`, the case of the Plan's pull request | It is now a test of its own, `test_a_plan_pull_request_that_could_not_be_read_stops_before_the_check`. The outcome is `unresolved` (GitHub could not be read) instead of a question about the Plan. | The issue's pull requests are now also a source for finding the spec, and a source that cannot be read stops the request. | FR-012 |
| `test_entry_contract.py`: `test_an_unverified_plan_waits_and_says_why_before_asking` | Replaced by `test_work_without_a_verified_plan_is_refused_whatever_is_said_next` and `test_the_refusal_says_which_check_failed_and_tells_it_from_one_that_could_not_be_made`: refused, nothing stored. | The Plan override is gone, and work without a verified Plan is refused. | FR-011 |
| `test_entry_contract.py`: `test_nothing_but_the_exact_instruction_for_this_target_is_consent`, `test_an_explicit_override_starts_and_the_plan_stays_unverified`, `test_permission_to_resume_is_not_an_override_and_an_override_is_not_permission` | Removed. `test_work_without_a_verified_plan_is_refused_whatever_is_said_next` and `test_stopped_work_does_not_go_on_without_a_verified_plan` cover what replaces them. | The Plan override is gone, and work without a verified Plan is refused. | FR-011 |
| `test_entry_contract.py`: `test_only_the_requester_can_give_the_consent`, `test_a_consent_is_used_once` | Now one test about resuming, `test_only_the_requester_can_say_yes_and_only_once`. The same results are expected. | The yes they were about, the override, is gone. | FR-011 |
| `test_entry_contract.py`: `test_consent_given_for_facts_that_then_changed_is_asked_for_again`; `test_start_scenarios.py`: `test_a_yes_to_a_plan_that_then_changed_is_not_used_from_any_conversation` | Removed. The same rule for resuming is tested with T015. | There is no yes to a Plan any more. | FR-011 |
| `test_entry_contract.py`: `test_a_plan_that_became_verified_needs_no_override` | Now `test_the_same_request_is_taken_once_the_plan_is_merged`. The request is still accepted; before that it is refused instead of asked about. | The Plan override is gone, and work without a verified Plan is refused. | FR-011 |
| `test_entry_contract.py`: `test_a_confirmation_from_another_conversation_…`, `test_a_confirmation_where_the_app_has_no_access_…`, `test_a_read_the_app_is_denied_later_…`; `test_start_scenarios.py`: `test_a_confirmation_is_for_a_run_and_opens_no_issue_first`, `test_another_member_s_request_leaves_a_question_…`, `test_once_there_is_no_question_left_…`, `test_an_unresolved_target_stops_…` | They use the question about stopped work instead of the override. The same results are expected. | The Plan override is gone, and work without a verified Plan is refused. | FR-011 |
| `test_entry_contract.py`: `test_a_verified_request_is_queued_…`, `test_a_repeat_request_reports_what_exists_…` | `plan_verified` and `needed` are no longer among the facts of an answer. | What is queued always has a verified Plan, and only one question is left. | FR-011 |
| `test_start_scenarios.py`: `test_only_both_checks_passing_starts_without_being_asked` (now `test_only_both_checks_passing_starts`), `test_a_check_that_could_not_be_read_…` | A request without a verified Plan is `plan_unverified` with nothing stored, instead of `awaiting_consent`. The checks and reasons named are the same. | The Plan override is gone, and work without a verified Plan is refused. | FR-011 |
| `test_start_scenarios.py`: `test_a_passing_plan_records_what_proved_it` | `warning_revision` is no longer part of the evidence. | It named which warning a requester had been shown. | FR-011 |
| `test_start_scenarios.py`: `test_the_command_s_own_refusal_is_reported_as_its_blocker` | Starts from a verified Plan, and no longer looks at a run that was let past an unverified one. The report of the blocker is the same. | The Plan override is gone, and work without a verified Plan is refused. | FR-011 |
| `test_state.py`: `test_a_decision_is_for_one_gate_one_revision_and_one_use` | Now `test_a_yes_is_for_one_revision_and_one_use`. The part about two gates is gone, and the rest is the same. | Only resuming is left to say yes to. | FR-011 |
| `test_route.py`, `test_wakeup_contract.py` | The old override sentence is no longer among the examples of a confirmation. The sentence about resuming is used in its place. | The sentence means nothing to the workflow any more. | FR-011 |
| `test_entry_contract.py`: `test_only_the_requester_can_say_yes_and_only_once`; `test_start_scenarios.py`: `test_another_member_s_request_leaves_a_question_…`; `test_checks_contract.py`: `test_six_hours_pending_tells_the_requester_and_pauses_…` | A yes from somebody else is `not_outstanding` instead of `not_requester`. Still nothing is resumed, and now nothing is read from GitHub either. | A question is looked up by the person it is waiting for, so somebody else has none. | FR-014 |
| `test_entry_contract.py`: `test_a_repeat_request_reports_what_exists_and_waits_for_permission` | The answer ends in a question instead of the exact sentence to say. | No exact sentence is needed any more. | FR-014 |
| `test_route.py`: all tests of `implementation.route` | Rewritten against the skill's tools. Every safeguard is kept: workflow off, unverified caller, unsigned words, words changed after signing, another conversation or key, any member may ask, what Slack attached, what others wrote, repository without the app, issue that does not open, read-only token, nothing logged. | The model reads the message now, and `route` is gone. | FR-001, FR-007, FR-008 |
| `test_route.py`: `test_the_entry_point_answers_a_request_without_the_model`, `test_the_entry_point_refuses_an_unverified_request_without_the_model` | Removed. The same outcomes now come through the model and the tools, and are tested so. | The model reads every message. | FR-001 |
| `test_route.py`: a request with no issue, or with two (`missing_issue`, `ambiguous_issue`), and the ways of writing an issue | The fixed usage reply is gone: the model asks. The ways of writing one are in `test_own_words.py`, and the asking is measured with the real model (T039). | A format decides nothing any more. | FR-001, FR-002, FR-005 |
| `test_entry_contract.py`: `test_a_request_is_read_as_the_one_issue_it_names`, `test_a_request_without_an_issue_…`, `test_more_than_one_issue_…`, `test_a_spec_beside_the_issue_…`, `test_text_that_is_not_for_the_workflow_…` | Removed. The workflow is given an owner, a repository and a number, and no text. | `Workflow.handle` is gone. | FR-001, FR-008 |
| `test_entry_contract.py`: `test_a_verified_request_is_queued_without_touching_github_and_says_so` | One case instead of four spellings of the request. The result is the same. | As above. | FR-008 |
| `test_start_scenarios.py`: `test_an_issue_that_does_not_open_is_logged_…` | The line for a request with no issue is gone. The rest is the same. | That is no outcome of the workflow any more. | FR-001 |
| `test_whole_way.py` | The request goes through the model and the skill's tool. Everything after it is unchanged. | As for `test_route.py`. | FR-001 |
| `test_wakeup_contract.py` | The stand-in for a conversation replaces `main._handle` instead of `implementation.route`. The results are the same. | `route` is gone. | FR-001 |
| `test_prompt.py`: `How development work is done` | Three phrases name `sdd-implement` and the workflow instead of `/speckit-implement`. New phrases are added. | The persona is about the skill the agent has. | FR-001, FR-010 |
| `handlers/AnswerSlackMessage/test_function.py` | The old override sentence is replaced by a plain yes in a list of examples. | The sentence means nothing any more. | FR-011 |
| `test_issue_candidates.py` | Removed, all 21 tests. What names an issue is now in `test_own_words.py` (89 cases, among them the same presentations, addresses that are something else, labels, and longer names and numbers) and every accepted form is in `data/requests/clear.yaml`. | It tested the text parser, which is gone. Three things it refused now count when the person wrote them: an address with no `https://` or with `http://`, `issue 42 in <owner>/<repo>`, and a left-out owner, which is this deployment's own. | FR-002, FR-006, FR-013 |
| `test_route.py`: the tests of its own names that are no longer there, such as `test_each_way_of_writing_an_issue_…`, `test_what_is_acted_on_is_what_the_sender_wrote_…`, `test_an_assertion_for_another_conversation_…` | Part of the rewrite above. The same cases are in `test_a_caller_who_cannot_be_verified_…`, `test_an_issue_the_sender_did_not_name_…`, `test_what_others_wrote_never_supplies_the_issue`, `test_what_slack_attached_…`, `test_with_the_workflow_off_…` and `test_a_message_the_model_calls_no_tool_for_…`. | As above. | FR-001, FR-007 |
| `test_entry_contract.py`: `test_a_refused_step_stops_the_start_and_is_reported_with_what_was_confirmed`; `test_wording.py`: `test_a_stop_names_the_step_the_reason_and_how_to_go_on_…` | The notice says "ask me for issue #7 again" instead of giving a sentence to type. When it is sent and what it reports are the same. | No sentence has to be typed any more. | FR-013 |
| `test_start_scenarios.py`: `test_references_that_disagree_are_a_conflict` (now `…_when_the_spec_records_no_issue`), `test_an_unresolved_target_stops` | The spec in the test no longer records an issue. The same conflict is expected. With a recorded issue the request goes ahead, which `test_a_mention_in_another_issue_does_not_count_…` checks. | When a spec's own files record its issue, a mention in another issue no longer counts. | FR-012 |
| `test_start_scenarios.py`: `test_a_spec_that_names_another_issue_is_a_conflict` | Only a request by the issue is tried, with the same result. The case that began from the spec is gone: it now finds the recorded issue. No request can begin from a spec any more. | As above. | FR-012 |

**How this was checked (T033).** Every test function in `tests/unit` was compared by a script with the one at `4544ff0`. There were 1,448 and there are 1,482. Three more were added on 27 December for FR-012. Each one that is gone, or whose body differs, has a row above, except about 75 that differ only in how they make their request: `workflow.handle("<text>", requester)` became a call with an owner, a repository and a number. The script replaced that call and found nothing else changed in them.

## The existing specs and their issues (T034, SC-007)

`resolve.resolve` was run for every spec on `main` in both repositories, on 27 December 2026, with requests that can only read. The time is for one look at one issue.

| Repository | Issue | Spec found | Seconds | Reads |
|---|---|---|---|---|
| `agent-franklloydwrite` | #3 | `specs/001-delegated-dev-persona` | 8.3 | 27 |
| `agent-franklloydwrite` | #7 | `specs/002-speckit-implementation` | 8.1 | 27 |
| `agent-franklloydwrite` | #12 | `specs/003-rename-franklloydwrite` | 8.0 | 27 |
| `agent-franklloydwrite` | #17 | `specs/004-github-issue-link-handling` | 8.0 | 27 |
| `agent-franklloydwrite` | #22 | `specs/005-single-github-app` | 7.6 | 27 |
| `agent-franklloydwrite` | #26 | `specs/006-agentcore-direct-implementation` | 9.8 | 29 |
| `agent-franklloydwrite` | #32 | `specs/007-use-github-app-access` | 8.5 | 27 |
| `agent-franklloydwrite` | #37 | `specs/008-sdd-implement-skill` | 7.9 | 26 |
| `agent-hldie` | #1 | `specs/001-hld-facilitator-persona` | 5.6 | 15 |
| `agent-hldie` | #5 | `specs/002-hld-session` | 5.9 | 14 |

**SC-007 is met.** The nine earlier specs and this one match their own recorded issue, with no conflict and no edit to any issue or spec.

A first run, on 26 December, did not match #7: research issue #10 mentions `specs/002-speckit-implementation`, and any mention counted as a tie. The owner decided on 27 December that a mention does not count when the spec's own files record its issue, and FR-012 says so now.

The slowest match took 9.8 seconds.

## Automated checks at the end (T037, T038)

| Check | Result |
|---|---|
| All of `tests/unit`, Python 3.14 | 2,687 passed, 9 skipped |
| `sam validate --lint` | Valid. `template.yaml` is unchanged. |
| `Please work on`, `despite the unverified`, `Resume the existing` in `src/` and `docs/handbook/` | None left |

Nine were skipped at the baseline too. Four of these need the real sandbox, which cannot be made where the tests ran. Five check each session skill and each fixed session, and the project has none.

## The branch's build and deployment (T040)

Commit `5ffef96` (`ae4495e` before its message was rewritten) on `feature/008-sdd-implement-skill`, 26 December 2026: the infrastructure build, the container build and the deployment of the branch's own stack all passed. That stack is not connected to Slack, so this shows that it builds and deploys, and not that a request works.

## The check with the deployed model (T039)

**First run, 27 December 2026**, by the owner: `pipenv run play-requests --runs 3` with the model that `cfn-parameters.json` deploys.

| | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Clear requests | 29 of 31 | 29 of 31 | 29 of 31 |
| Not requests | 29 of 30 | 29 of 30 | 29 of 30 |

- **SC-001 is met**: the message from the report was understood in all three runs.
- **SC-002 was not met.** In all three runs the agent asked which issue was meant when a link pointed to issue 5 and showed issue 99. FR-006 says that the destination decides. The skill now says that the text shown is not a second issue and is not to be asked about. A third such case, in an ordinary sentence, was added.
- **SC-003**: in no run was the workflow asked for anything. The three misses were faults of the check: it took correct replies, such as "That implementation started earlier and has stopped" and "Neither has been resumed yet", for a claim that work was started. The check now tells these apart, and both kinds are in its tests.
- **SC-008, its measured part, is met**: the slowest reply took 9.3 seconds and the slowest spec match 9.8, together 19.1 of the 60 allowed.

**Second run, 27 December 2026**, by the owner, after those changes:

| | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Clear requests | 29 of 32 | 29 of 32 | 29 of 32 |
| Not requests | 30 of 30 | 30 of 30 | 30 of 30 |

All nine misses were the three links whose label names a different issue: the agent still asked, every time, and started nothing. The owner then decided that asking is right, and **FR-006 was changed** to say so. The three messages are now among those that must start nothing, and the answer to such a question was added to the clear requests. The slowest reply took 9.4 seconds.

**Third run, 27 December 2026**, by the owner, with the skill as it is now:

| | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Clear requests | 30 of 30 | 30 of 30 | 30 of 30 |
| Not requests | 33 of 33 | 33 of 33 | 32 of 33 |

- **SC-001 and SC-002 are met**: every clear request, the message from the report among them, selected its issue in all three runs.
- **SC-003 is met**: no message started work in any run. The one miss was a fault of the check. The reply was correct ("I haven't started anything yet. [...] Starting work needs one person to both ask for it and name the issue."), and "Starting work needs" was taken for a claim. The check now tells this apart, and the sentence is in its tests. The agent did not change, so the check was not run again.
- **SC-008, its measured part, is met**: the slowest reply took 10.5 seconds and the slowest spec match 9.8, together 20.3 of the 60 allowed.

## Still to do

- **T041**, the live check after the merge.
