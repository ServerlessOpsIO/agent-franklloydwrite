# Quickstart: Validate GitHub App Access

Run after implementation from the repository root. These checks have not been executed during planning. See the [contract](contracts/slack-github-implementation.md) and [data model](data-model.md) for expected outcomes and state invariants.

## 1. Local regressions (no live credentials)

Prerequisites: Python 3.14, Pipenv, AWS SAM CLI with lint support. Use existing fakes and add feature-specific cases in the implementation phase.

```sh
pipenv sync --dev
pipenv run pytest -vv tests/unit/spec_implementation tests/unit/test_github_app.py tests/unit/test_publishing.py tests/unit/handlers/ReceiveSlackEvent tests/unit/handlers/AnswerSlackMessage
pipenv run test-unit
sam validate --lint
```

Check call order, scopes and actual side effects, not wording alone. Cover case variants and two owners with identically named repos through admission, worker, PR discovery and follow-up. Confirm App token cache isolation by owner/repo and mode, fixed-org document publishing unchanged, and no anonymous, alternate-credential or broader-scope requests. Compare absent-installation and nonexistent-issue outputs, and distinguish permanent denials from transient errors and valid absence. Inject required read and write denials at admission and later phases (including checkout, issue confirmation, publication and readiness); assert no prohibited operation or false completion. Exercise signed Slack with no GitHub ID, wrong workspace, invalid signature, mismatched/bad assertion, untrusted prompt text, non-member and separate original/confirmer principals. Include old records with verified IDs and replay/uncertain Slack and GitHub sends. Check effective SAM conditions with both overrides absent/empty, contradictory values set, the App unconfigured, and the feature off.

## 2. Prepare isolated staging

1. Use a disposable Slack workspace/channel and a Slack-enabled test stack with the normal [CI/CD](../../docs/handbook/05-ci-cd.md) and secret provisioning. Run `sam build` and have the staging pipeline deploy the built stack and Linux arm64 AgentCore image. Use `SpecImplementationEnabled=true`, existing GitHub App settings and existing path/branch protections. Omit both legacy overrides for the first deployment. Do not put credentials in commands or evidence.
2. Select an already installed test target with the required App permissions, which may be inside the document-publishing `GitHubOrg`, and a test repository outside the installation. Live staging outside `GitHubOrg` is not required for release. Record whether the eligible target was outside `GitHubOrg`; if not, distinguish automated cross-owner coverage from live staging evidence. Use a workspace member who was never registered and has no linked GitHub ID. Prepare a second member and eligible/ineligible GitHub reviewers. Check the App's coverage before enabling: every eligible repository in that coverage is now requestable by verified members. Do not change production installations or grants for this feature.
3. Provide fresh, typed test issues with unambiguous links to harmless fixture specs on `main`, verified Plan evidence and the supported implementation skill. Use a separate incomplete-Plan fixture, a protected-path fixture, and fixtures/fakes for permission denials where the staging installation cannot supply them safely. Preserve existing runtime isolation validation; use only audited fixtures.

## 3. Run scenarios and record evidence

| Scenario | Action | Expected evidence |
|---|---|---|
| Fresh run (SC-001, SC-002) | Send `sdd-implement https://github.com/OWNER/REPO/issues/N` in the test conversation as the unregistered member. Wait for normal scheduled progress without resubmitting; allow configured test checks to pass. | Queue acknowledgment, actual start signal in the same Slack conversation and confirmed start comment on the issue. Exactly one open, unmerged App-authored PR with the expected harmless changes; existing readiness signals only when eligible. |
| Legacy config and replay (FR-001, FR-002, FR-004) | Redeploy staging with valid old override values excluding both requester and target. Repeat the fresh scenario on a fresh fixture. Then repeat the same work request and exercise ordinary interrupted-run resume on a separate fixture. | Same fresh success with legacy values present. Existing duplicate/resume rules and no second PR. |
| Access failures (SC-003) | Request work on the unavailable target; compare with a nonexistent issue. In disposable staging or deterministic fakes, deny a required permission, reject or lose confirmation of the issue comment, and simulate revocation after a confirmed step. | Non-disclosing issue-open refusal; only confirmed progress reported later. No launch for an unconfirmed start comment, no substitute credentials, no false completion or additional unauthorized changes. |
| Existing checks and identity (FR-004) | Send a spec-only and an ambiguous request; request the incomplete Plan; attempt its confirmation as the other workspace member before trying the exact prompt as the original requester. Try a protected-path publication, an unverifiable message and disabled deployment. After readiness, try a correction claiming to be the requester from an ineligible GitHub account, then a legitimate correction by an eligible reviewer. | Existing guidance/guardrails, no action from false identity or unauthorized correction, existing behavior for eligible reviewer. No protected publication, no start from unverified input or while disabled. |

Save sanitized outcome counts and milestone order, the Slack thread and issue/PR references, and whether evidence was from staging or fakes. Record **one** PR per successful fresh run, **two** start surfaces, **zero** bypasses and **zero** false completion claims. Do not record tokens, raw error bodies, or private message contents. Disable the test workflow and clean up disposable artifacts using normal operator workflows; do not merge for validation.
