# Quickstart: Validate the Single GitHub App

Run from the repository root **after implementation**. No scenario in this guide was executed during planning. See the [contract](contracts/github-app.md) for the input matrix, token profiles and denial behavior, and the [data model](data-model.md) for state and secret boundaries.

## 1. Local regressions (no AWS or GitHub credentials)

Install Python 3.14, Pipenv and the AWS SAM CLI with lint support. Use the committed lock file.

```sh
pipenv sync --dev
pipenv run github-app manifest
pipenv run pytest -vv tests/unit/test_github_app.py tests/unit/test_github_app_setup.py \
  tests/unit/test_publish.py tests/unit/test_publishing.py \
  tests/unit/spec_implementation tests/unit/spec_runner
pipenv run test-unit
sam validate --lint
```

Expected: the CLI prints the one supported registration manifest; it does not call GitHub or show credentials. Tests and lint pass with no newly failing cases. Review the named suites for these assertions:

| Scenario | Expected evidence |
|---|---|
| Credential and feature gates | Test the cases in the contract's condition matrix, including each missing credential independently with everything else ready. Shared defaults, pattern and `NoEcho` remain; no retired input, runtime alias or second App key store. No implementation resources when off; publishing doesn't depend on implementation opt-in. |
| Same App, distinct scopes | Configure fake shared client ID and key reference, and exercise publishing, conversational reads, and coordinator operations through default credential lookup. Inspect token-request payloads for exact repository and scopes; public anonymous reads don't mint a token. |
| Isolation and refusals | Inspect template IAM, task role, task definition and actual dispatched job overrides for no App credential path to the runner. Exercise unauthorized requester and repository, protected paths, missing installation, and denied permissions; inspect the action trace for unchanged outcomes, no unauthorized runner launch or progress, and no alternate credentials or scope escalation. |
| Failure and correction | Keep the existing failure, retry and replay tests green (including a refused push and unreadable required checks). Verify that authorized required-check and review corrections retain their existing bounds and ownership checks, and unauthorized/stale corrections do not publish. |

## 2. Prepare staging

- Use a disposable, approved repository in the staging stack's `GitHubOrg` and a stack you are authorized to deploy. Start from the normal branch deployment for the implementation revision. Keep default CI stacks off; apply opt-in parameters only to staging. Use an isolated staging Slack connection or the existing trusted ingress path; an unsigned direct invocation cannot start implementation. On a stack without Slack, observe milestones on GitHub rather than expecting Slack notifications.
- In GitHub App settings, use the **existing** shared App. Compare its repository permissions with the manifest, add only the missing required permissions, approve any installation updates, and select the approved repository. The manifest command above is read-only; editing the manifest does not update the live App. Do not run `github-app create` for this smoke test. Keep branch protections and never give workflow permissions or bypass rights.
- Configure `X_GITHUB_APP_CLIENT_ID` and `X_GITHUB_APP_PRIVATE_KEY_B64` through the existing protected deployment sources. Verify the deployment maps them to the shared parameters; do not paste the key into shell commands, chat, or validation notes. Remove any retired overrides.
- Keep the [existing rollout gate and prerequisites](../002-speckit-implementation/validation.md#staging-verification). Substitute the existing shared App wherever the prior guide refers to a separate registration. Prepare the approved typed Feature issue, linked merged Plan PR, planned tasks on `main`, target `/speckit-implement` command, observable rules/checks, and signed mapped requester; verify durable store, scheduled worker, and runner image availability. If needed, build and push the runner per the [operator guide](../../src/common/common/spec_implementation/README.md#the-runner-image):

```sh
# Set REGISTRY, ORG, IMAGE and TAG for the authorized staging ECR repository first.
docker buildx build --platform linux/arm64 --file src/spec_runner/Dockerfile \
  --tag "$REGISTRY/$ORG/$IMAGE-spec-runner:$TAG" --push .
```

- In the staging deployment's parameter overrides, set `SpecImplementationEnabled=true`, set `SpecImplementationRepositories` to the approved `owner/repo`, set `SpecRunnerTag` to the pushed tag and configure `SpecImplementationPrincipals` for the signed requester; preserve the protected path policy. For example, update the branch-deployed stack with a CloudFormation change set using its current template and previous shared credential values. Review the change set before executing; verify that only one GitHub App key store is referenced and that workflow resources are present. Do not opt in production until the existing T032 rollout gate passes. The two feature-specific smoke checks below are for single-App feature acceptance only; collect the remaining T032 live evidence separately as a release activity using the shared App. This separation does not waive any staging prerequisite.

## 3. Run two feature-specific live checks

1. **Basic App-backed interaction:** Finish a staging guided session with a harmless document and ask to open a pull request in the approved repository. Give the normal publishing confirmation where required. Expect one document PR on its publishing branch, attributed to the shared App. An anonymous repository read alone does not count.
2. **Authorized implementation:** In the signed, mapped staging conversation send `sdd-implement https://github.com/<owner>/<repo>/issues/<number>` with the prepared issue. Observe task delivery, the open implementation PR and the ready-for-review notice on the issue after required checks on the applicable head pass (and the requester notice where Slack is connected). Expect the same App actor as the publishing PR, no merge or default-branch update. Do not force a failure or correction just for this feature's smoke test; use the regressions above for those paths.

Record sanitized evidence: commit tested, test results, approved repository, PR and issue links, App actor/login or ID, check outcomes, readiness notice and runner isolation assertion. Do not record private keys, tokens, proprietary content or message text. If a required capability is denied, do not treat the run as a pass. Check intended installation and documented grants; fix the configuration without broadening permissions beyond the contract. Keep normal stacks off and use existing controls to disable staging implementation after validation if it is no longer needed; do not disable publishing by deleting shared credentials unless both workflows should stop.
