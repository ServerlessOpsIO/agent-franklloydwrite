# Quickstart: Validate Spec Kit Implementation

Run from the repository root **after the feature and its tests are implemented**. See the [invocation contract](contracts/sdd-implement.md) for inputs and the [data model](data-model.md) for expected transitions. This guide does not imply any scenario has run.

## Local verification (no GitHub or AWS credentials)

Prerequisites: Python 3.14, Pipenv, and the checked-in lock file. The feature test directory below is planned; use the existing `pipenv run test-unit` command as the regression suite.

```sh
pipenv sync --dev
pipenv run pytest -vv tests/unit/spec_implementation
pipenv run test-unit
```

Run the feature scenarios through the ingress, coordinator, fake GitHub and runner, and a fake clock/dispatcher. Assert recorded skill calls and the ordered remote mutation trace, not just reply text.

| Scenario | Fixture/action | Expected evidence |
|---|---|---|
| Resolve and gate (SC-001, SC-002) | Run issue input and spec input in separate runs; exercise each reference direction, conflicting references, all four boolean Plan combinations, and denied reads on both checks. Include wrong PR head/repo and tasks existing only off `main`. | Entries resolve to identical target/branch. Only both-pass starts unaided. Every failed/unavailable item gets a reason. Conflicts, unknown native type, or incomplete identity resolution stop without invocation. |
| Explicit consent and duplicate requests | Replay an acknowledgement, a stale/other-target consent, then a valid override; have the skill reject missing tasks. Repeat with a real owned branch/open PR, an unrelated branch collision, and simultaneous requests. | No work for invalid consent; valid override invokes but does not mark Plan verified, and surfaces prerequisite blocker. Repeat needs explicit resume; does not imply override or permit overwriting; at most one writer. |
| Task delivery (SC-003) | Use at least two independent task groups. Inject a rejected push, PR creation failure, and timeout after an accepted GitHub write. | Both success-path commits have task IDs; first remote update is confirmed before second commit is created. PR and link only after all work is pushed. On push failure no PR; on PR failure no open/completion milestone. A replay confirms an existing write instead of duplicating it. |
| Checks (SC-004) | Supply pending, fixable failure, unfixable failure, unavailable rule/status reads, no required rules, and passing results. Restart the worker, advance the clock, fire duplicate ticks, and change the reported head. | Pending survives restart and resumes without a user message. Fixable failure pushes once for that head and rechecks; obsolete results cannot complete; failure/unavailable produces blocker, not completion. Pass or affirmatively no required checks completes without a merge. |
| Review authority (SC-004) | Supply FYI/quoted directions, unauthorized and explicit comments, all three eligible roles, duplicates, edited/deleted comments, assignment removal, and mismatched display names. | Only explicit current in-scope authorized directives can produce edits; no replay, adoption of an unrelated head, or change after authorization goes stale. Validate result on the corrective head. |
| Capability failures | Use missing `/specify-implement`, incompatible runner output, an out-of-policy path, invalid job lease, and insufficient App permissions. | Specific blocker, no substitute skill or credential fallback, no protected/default branch/workflow write, no false progress. Existing guided-session and document publishing tests still pass. |

## Opt-in staging verification

Use a disposable, approved GitHub repository (not a production repository), a staging deployment from the normal branch pipeline, and a staging Slack channel or trusted ingress. Configure the target-restricted implementation App, bounded runner, durable store and active scheduled tick; use a mapped requester plus authorized and unauthorized test commenters. Verify the App's branch/issue/PR/check/authorization capabilities without granting extra rights as a workaround.

1. Prepare a typed `Feature` issue and `specs/<spec_name>` with two harmless independent tasks, and an audited fixture that exposes the exact `/specify-implement` command. Merge `plan/<spec_name>` to `main` and link that PR from the issue. Arrange an existing harmless required CI check that can be left pending, then made to fail for an in-scope reason and pass after a correction. The workflow under test must not modify the CI definition itself.
2. In the staging conversation, send `sdd-implement https://github.com/<owner>/<repo>/issues/<number>`. For the spec-input variant, reset via a fresh equivalent fixture or use a separate isolated fixture to avoid triggering duplicate protection. Repeat the same request on an existing branch/PR and confirm no new work without explicit resume.
3. Inspect the issue, branch history, open PR and structured operation trace. Confirm target invocation on `feature/<spec_name>`, ordered task commits and pushes, and the issue's start and PR-open comments. While the required check is pending, wait beyond one poll interval without sending another message: the scheduled worker should recheck but not post completion.
4. Allow the in-scope failure to surface. Verify a corrective commit and checks for the new head. When the current required result passes, verify exactly one completion comment linking the still-open PR. Exercise authorized/unauthorized comments and verify that only the authorized request changes the branch; check results for its new head again. Separately exercise an unavailable/unrelated required result to see the issue blocker.
5. Confirm the app never merged, force-pushed or wrote to `main`, and that no tokens, comment text, model text, or repository contents entered logs. Record evidence in the implementation's validation notes. Clean up disposable artifacts through a human operator; no automatic cleanup or merge is part of this feature.
