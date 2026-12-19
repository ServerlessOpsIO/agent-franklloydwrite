# Validation: GitHub Issue Link Handling

**Date**: 2026-12-19 | **Branch**: `bug/004-github-issue-link-handling` | **Guide**: [quickstart.md](quickstart.md)

Local results come from the unit suites, which use the fake Slack and GitHub fixtures. No live Slack
workspace, deployment or GitHub repository was used, so every live smoke case in section 2 of the
quickstart is recorded as not run.

## Test runs

| Run | Result |
|---|---|
| Baseline on `main` before any change, `pytest tests/unit` | 1718 passed, 5 skipped |
| Focused suites after the change (spec implementation, both Slack handlers, GitHub App) | 988 passed |
| `tests/unit/common/test_agentcore.py`, run by itself | 23 passed |
| Full unit suite after the change, `pipenv run test-unit` | 2050 passed, 5 skipped |

Two things about running them:

- The focused command in section 1 of the quickstart stops at collection, with
  `ModuleNotFoundError: No module named 'common.test_agentcore'`. It does the same on `main` without this
  change: `tests/unit/common` is a package named `common`, and it collides with `src/common` when
  `tests/unit/spec_implementation` is collected first. The full suite collects in another order and is
  not affected. The focused suites were run with `tests/unit/common/test_agentcore.py` in a run of its
  own.
- A shell with `AWS_PROFILE` set to a profile that does not exist fails the `ReceiveSlackEvent` tests and
  one `test_agentcore` test. Unset it for the run.

## Success criteria

| Criterion | Local result | Evidence | Live smoke |
|---|---|---|---|
| SC-001: five patterns select the issue on the first request | Pass | `test_route.py::test_each_way_of_writing_an_issue_selects_it_on_the_first_request`, for both introducers and the bare URL with no, literal and escaped brackets. The run is for fixture issue 7 and issue 99 is never read. | Not run |
| SC-002: a label never selects an issue, and a pull-request link starts nothing | Pass | The same test for the two conflicting labels; `test_a_link_that_is_not_an_issue_starts_nothing_whatever_its_label_says`, with zero GitHub calls. | Not run |
| SC-003: spec-only, missing and multiple issues start nothing; mixed uses the issue | Pass | `test_entry_contract.py`: `test_a_request_without_an_issue_is_asked_for_one_and_nothing_is_fetched`, `test_more_than_one_issue_is_asked_about_before_any_of_them_is_looked_at` (including one inaccessible and one unapproved issue), `test_a_spec_beside_the_issue_is_not_read_and_the_issue_s_own_spec_is_used`. Each asserts no App or GitHub call, no stored run and no launch after a scheduler tick. | Not run |
| SC-004: an issue that cannot be opened starts nothing, with retry advice only for an explicit temporary failure | Pass | `test_start_scenarios.py`: neutral reply for 404, 403, 401, 410, a redirect, no answer, a malformed or mismatched object and a pull request; retry advice for 500, 502, 503 without `Retry-After`, 429 and rate-limit 403, on the issue read and on App setup. One read of the issue, none after it, no run, write or launch. Unapproved repository: `test_a_repository_the_deployment_has_not_approved_is_refused_before_fetching`. | Not applicable: the quickstart asks for fake GitHub here |
| SC-005: slash, query and fragment variants are the same issue | Pass | `test_route.py::test_a_slash_a_query_and_a_fragment_name_the_same_issue_alone_or_together`; `test_issue_candidates.py` for the rejected shapes (extra path, double slash, lookalike hosts). | Not run |
| SC-006: previews, attachments, forwards and shares are ignored | Pass | `ReceiveSlackEvent` queues only the event's `text` for each of the four fixtures; `AnswerSlackMessage` signs only that text as `origin.said`; `test_route.py::test_an_issue_only_in_what_slack_attached_starts_nothing` and `test_the_writers_own_issue_is_chosen_whatever_slack_attached`. A verified sender with no signed body assigns nothing from the prompt. | Not run |

Log redaction: `test_route.py::test_neither_the_message_nor_github_s_error_is_logged` and
`test_start_scenarios.py::test_an_issue_that_does_not_open_is_logged_by_outcome_and_never_by_what_github_said`
put markers in the Slack body, a link label and GitHub's error text, and find none of them in what is
logged at the Slack assignment, App setup and issue read. The lines hold an outcome and one fixed word.

## What did not change

- No package was added: `Pipfile` and `Pipfile.lock` are as they were.
- No Slack scope, GitHub App permission, stack resource or parameter changed: `template.yaml` and `apps/`
  are as they were.
- No stored schema changed: the run record and the queued Slack message have the fields they had.
- Runner behavior is unchanged. Only the scheduled function starts a runner.
- Slack ingress needed no change. It already queues the event's `text` and nothing Slack attached.

## What changed for people who use it

- `sdd-implement <owner>/<repo>:specs/<name>` no longer starts work. It is answered by asking for an issue.
- An issue URL with a query or a fragment, which was refused before, now selects its issue.
- A notice that a run stopped now says to ask again with `Please work on <owner>/<repo>#<number>`, where
  it gave the spec form before.
- The outcome code `invalid_request` in the agent's request log is replaced by `missing_issue` and
  `ambiguous_issue`. `issue_not_opened` is new.

## Not run

The Slack sandbox smoke test (quickstart section 2, steps 1 to 4) was not run. It needs a deployment with
the workflow turned on, a mapped Slack requester and a disposable approved repository with fresh
issue and spec pairs. Run it there before turning the workflow on, and add the results to this file.
