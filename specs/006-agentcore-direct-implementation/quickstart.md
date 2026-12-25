# Quickstart: Validate AgentCore Direct Implementation

Run after implementation from the repository root. Use the [contract](contracts/direct-implementation.md) for expected behavior and the [data model](data-model.md) for durable states. None of these validations has run in planning.

## Local regression (no live credentials)

Install Python 3.14, Pipenv and AWS SAM CLI. Use the checked-in lock and repository test commands:

```sh
pipenv sync --dev
pipenv run pytest -vv tests/unit/spec_implementation
pipenv run test-unit
sam validate --lint
```

Use test doubles for GitHub, Slack, time, the internal wake-up, and the direct execution adapter. Assert actual call counts and mutation order as well as wording. Exercise overlapping/stale wake-ups, process loss around checkpoint publish and Slack send, and protected path rejection. Confirm the stack can enable implementation without `SpecRunnerTag`; no runner resources or runner-only grants exist, and disabling implementation leaves normal Slack conversation and document publishing intact. Local fakes do not prove real runtime isolation or lifecycle behavior.

## Set up Slack-connected staging

1. Use a disposable GitHub repository, an isolated Slack workspace/channel and a Slack-enabled test stack. An ordinary branch stack without Slack is insufficient; use the [normal build pipeline](../../docs/handbook/05-ci-cd.md) with the staging equivalent of its Slack-enabled settings, not the production channel. With staging AWS credentials, run `sam validate --lint` and `sam build`; deploy the built stack and its Linux arm64 agent image with the test environment's SAM pipeline and normal secret provisioning. Do not put credential values on a command line or in the evidence log.
2. Use the existing [shared GitHub App](../../docs/handbook/11-github.md), installed in the disposable repository at its existing permission scope. Set `SpecImplementationEnabled=true` only in the controlled test stack, set `SpecImplementationRepositories` to `owner/repo`, and configure `SpecImplementationPrincipals` to map the test Slack principal to a numeric GitHub user ID. Keep `SpecImplementationProtectedPaths` and branch rules. Supply the existing `GitHubAppClientId` and `GitHubAppPrivateKey` using normal provisioning. Do not provide a runner tag, image, broker or Fargate service. Verify rule, runtime and stack configuration before submitting work.
3. Prepare a typed `Feature` issue pointing to an eligible target spec (two harmless task groups, completed Plan and linked merged `plan/<spec_name>` PR). The audited fixture must expose the real `/specify-implement` skill. Preconfigure a harmless required check that can be held pending, then failed and made to pass without the agent modifying its workflow. Prepare a mapped requester, an authorized review commenter and a separate unauthorized commenter. Use fresh equivalent issues/specs where a test needs a fresh run.
4. Save only sanitized run IDs, relevant PR/issue references, commit SHAs, outcome counts and timings in the implementation validation notes. For the isolation tests use only synthetic markers, never actual credentials, and an owned test network endpoint. Do not enable external rollout until all four runtime evidence gates pass.

## End-to-end scenarios and evidence

| Scenario | Action | Expected evidence |
|---|---|---|
| Fresh delivery (SC-001, SC-002) | Send `sdd-implement https://github.com/<owner>/<repo>/issues/<number>` in the staging Slack thread with the mapped requester. Wait for scheduled progress without resubmitting; first hold, then allow the required check. Repeat with no required checks configured in a separate fixture. | Short admission response; AgentCore executes the target skill. Confirm the start milestone, ordered task-group commits, one open PR, and its issue milestones. While pending, no ready notice. When eligible, one issue readiness update and one ready-for-review Slack notice link that same PR; no merge or separate runner. |
| Admission and replay (SC-004) | Send `sdd-implement specs/<name>`; use an unauthorized principal, an unapproved repo, then an unverified Plan without confirmation. Separately repeat a valid request against the existing branch/PR, and exercise the normal explicit resume against an interrupted run. | No execution in the four negative cases. No automatic duplicate PR on repeat; authorized resume uses confirmed progress. |
| Blocked and unverified (SC-003) | Use a fixture missing the exact skill; inject a publication rejection, unobservable checks and an unconfirmed issue milestone in separate runs. Exercise one fail-to-pass CI correction and a persistent required failure. | Step and reason in Slack when available; no false readiness, bypass or fallback. Unconfirmed milestone retries follow the issue journal. Persistent failure is not corrected repeatedly. |
| Slack transport (FR-007) | After issue readiness, inject a documented definitive rejection for the first notice, then allow the next tick to send normally. Repeat with all attempts definitively rejected, and separately with an ambiguous send (including an accepted post with a lost response). | Exactly one attempt per send; bounded retries only for definite rejection (at most three total with default). No extra attempt while uncertain, no claim of delivery on ambiguity, no new repository work or repeated issue update. |
| Review correction (FR-009) | After confirmed readiness, add an explicit `@<App name>` correction directive from the eligible reviewer. Keep the corrected head pending before passing it; separately exercise an unauthorized or withdrawn directive. | On a published authorized correction, withdrawal then ready-again notices reach the original requester for the same PR; renewed readiness follows new head checks and confirmed issue milestones. Unauthorized or withdrawn directives cannot publish stale work. |
| Isolation and runtime probes (SC-005; RT-1–RT-4) | Execute the audited fixture across implementation and both correction modes; check that synthetic credential and unrelated-workspace markers outside the attempt are unreadable by subprocesses while a normal HTTPS request to the test endpoint succeeds. Observe tool/model readiness, elapsed time and cleanup. Interrupt a run between two task groups and exercise lease takeover and resume; verify scoped service calls and the notice outcomes above. | Evidence for each [runtime gate](research.md#runtime-prerequisites--open-pending-manual-testing) including what runtime settings were required. No marker, secret or repository payload in logs; no stale publication, duplicate push or residual workspace access. Failure to prove the boundary is a rollout blocker, not permission to loosen it. |

Disable spec implementation on the test stack when finished and clean up disposable GitHub and Slack artifacts through their normal operator workflows. Do not merge as part of validation.
