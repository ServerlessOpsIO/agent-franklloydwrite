# Validation: Spec Kit Implementation

What was run for this feature, and what it showed. It follows [`quickstart.md`](quickstart.md).

**Summary**

- Local verification: **passed**. Every scenario in the quickstart's table is covered by tests that pass.
- Opt-in staging verification: **not run**. See [Staging verification](#staging-verification).
- The workflow stays off by default. It must not be turned on in a deployment on the strength of this page.

## Local verification

Run on 2026-12-09 at commit `ea0a6ea` (T001–T030), with Python 3.14 and the checked-in lock file, and with
no GitHub or AWS credentials. GitHub, the runner, the model, the table, the bucket, the clock and the
dispatcher are stand-ins in these tests.

| Command | Result |
|---|---|
| `pipenv run pytest -vv tests/unit/spec_implementation` | 513 passed |
| `pipenv run pytest -vv tests/unit/spec_runner` | 41 passed |
| `pipenv run test-unit` | 1718 passed, 5 skipped |
| `cfn-lint template.yaml` | no findings |
| `sam validate --lint` | valid |

The 5 skipped tests are parametrized over files that do not exist in the repository
(`tests/unit/test_play_session.py`, `tests/unit/test_skills.py`). They are skipped on `main` as well, and
this feature does not touch them.

### Scenarios

The tests assert the recorded calls to the repository's command and the ordered writes to GitHub, not
only the text of a reply.

| Scenario | Result | Where it is tested |
|---|---|---|
| Resolve and gate (SC-001, SC-002) | Passed | `test_start_scenarios.py`: both entries resolve to the same target and branch; a reference in either direction; conflicting references; an issue without a native type; each of the two Plan checks made even when the other fails; only both passing starts unaided; a read that fails is "unavailable", not a pass or a failure; a linked pull request with the wrong head or repository; tasks that exist only off `main`. `test_entry_contract.py`: the two forms read exactly; an unapproved repository refused before anything is fetched. |
| Explicit consent and duplicate requests | Passed | `test_entry_contract.py`: only the exact sentence for this target is consent; consent is used once, only by the requester, and is asked for again when the facts changed; an override starts the work and the Plan stays unverified; a repeat request reports what exists and waits; permission to resume is not an override; a branch the workflow did not make is never written to; ticks and requests that come twice start one run. `test_start_scenarios.py` and `spec_runner/test_runner.py`: the command's own refusal for missing tasks is reported as its blocker. |
| Authorized resume | Passed | `test_entry_contract.py`: a resume goes on without doing anything twice; progress that does not match stops with an explanation. `test_delivery_replay.py`: a push accepted and not answered is confirmed and not repeated; a pull request whose creation is uncertain is opened once after a resume; a comment posted and not answered for is found, not posted twice. `test_branch.py`: what is found under the branch name and whose it is. |
| Task delivery (SC-003) | Passed | `test_delivery_contract.py`: each task group is one commit naming its tasks; a commit is pushed and confirmed before the next is made; the pull request opens only after all of it is pushed; a rejected push opens no pull request; a pull request that cannot be opened claims no milestone; the issue records the start and then the open pull request. `test_delivery_replay.py`: the same result sent twice is published once; writes whose answer was lost are confirmed, not repeated. |
| Checks (SC-004) | Passed | `test_checks_contract.py`: pending checks followed across restarts with no further message; an optional failure reported, not corrected and not in the way; one correction for a required failure, checked on the new head; a failure that persists is reported and not tried again; a pass and then a later failure allows another; unreadable rules or results block and are never taken for none; no required checks is ready only when that was read; repeated looks say ready once and merge nothing; six hours pending pauses. `test_checks.py`: results of another commit say nothing of this one; required sources; the test merge commit. |
| Review authority (SC-004) | Passed | `test_review_contract.py`: remarks, quotations and code change nothing; a request from someone without the right changes nothing; the requester, a person with write access and a requested reviewer are each obeyed; a name is not an identity; a bot is never obeyed; a request is carried out once; one edited, deleted or taken back while it is worked on is not published; a right lost before the work starts, or before publication with the comment unchanged, publishes nothing; a change after readiness makes it pending and then ready anew on the corrective head. `test_review.py`: what is and is not a request, and what takes one back. |
| Capability failures | Passed | Missing command: `test_start_scenarios.py`, `spec_runner/test_runner.py` (nothing else is run in its place). Runner output that is not of the contract's shape, stale or replaced jobs, tokens that are not the job's: `test_broker.py`. A path outside what is allowed, a workflow file, `main`, a forced update: `test_delivery_replay.py`, `test_github_transport.py`, `spec_runner/test_checkpoint.py`. A lost lease: `test_delivery_replay.py`, `test_journal.py`, `test_state.py`. Writes that GitHub refuses: `test_entry_contract.py`, `test_delivery_contract.py`. No merge, close, delete or force exists in the transport: `test_github_transport.py`. |

Also covered: the deployment's resources exist only where the workflow is on, the runner's network has no
way out and its role allows nothing (`test_infrastructure.py`, `spec_runner/test_runner_image.py`); the
agent routes a request only for a verified, listed sender and leaves every other message to the model
(`test_route.py`, `test_identity.py`); and a log line holds a fixed word, the run's IDs and named facts,
and nothing else (`test_logs.py`).

### Guided sessions and document publishing are unchanged

The 1164 tests outside this feature pass, with the same 5 skipped as on `main`. That includes the guided
session (`tests/unit/session/`, `test_play_session.py`, `test_skills.py`, `test_prompt.py`), document
publishing (`test_publish.py`, `test_publishing.py`, `test_github_app.py`, `test_repositories.py`) and
Slack (`tests/unit/common/`, `tests/unit/handlers/`, `test_slack_*.py`).

Three test files that existed before were changed, by addition:

| File | Change |
|---|---|
| `tests/unit/common/test_agentcore.py` | New tests: the ingress signs who sent a message. Existing tests unchanged. |
| `tests/unit/handlers/AnswerSlackMessage/test_function.py` | New tests: the signed sender is passed on. Existing tests unchanged. |
| `tests/unit/test_image.py` | One line: the agent's image now also holds `common/spec_implementation`. |

`common/github/app.py` gained one attribute so that another app can ask for its own permissions. The
document publisher's permissions are asserted unchanged in `test_github_transport.py`.

### The branch pipeline

The `Branches` workflow ran on every phase's push to `feature/002-speckit-implementation`: unit tests,
`sam validate --lint`, `sam build`, the agent image build and a deployment of the branch's stack.

| Pushed at | Phase | `Branches` |
|---|---|---|
| `9d6845e` | 4, task delivery | success |
| `d202dec` | 5, checks and review | success |

Those stacks have the workflow off, as `cfn-parameters.json` passes none of its parameters. So the
pipeline shows that the template deploys with the workflow off and that the rest of the stack is
unaffected. It does not show the workflow's own resources deploying.

### Where the implementation goes beyond, or stops short of, the spec's wording

- A readiness-pending comment is posted after any correction that follows a readiness report, whether it
  was for a check or for a review request. The spec requires it for review corrections.
- A pull request refers to its issue with `Refs #<number>`, so merging it does not close the issue.
- The limits listed under "Known limits" in the
  [operator's page](../../src/common/common/spec_implementation/README.md) apply.

### What local verification does not show

- That GitHub behaves as the stand-in does: the native issue type, rules and branch protection as the
  App sees them, the test merge commit, and who is a requested reviewer.
- That the workflow's resources deploy: the runner's network and endpoints, the Fargate task, the broker
  API, the table, the bucket and the scheduled rule are linted and asserted in the template only.
- That the runner image builds and runs the repository's command with a real model.

## Staging verification

Not run. What stands in its way is recorded with T032.
