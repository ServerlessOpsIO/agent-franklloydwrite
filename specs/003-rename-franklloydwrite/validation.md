# Validation: Rename Agent to FrankLloydWrite

What was done and checked for this feature, and what is still open. It follows [`tasks.md`](tasks.md)
and [`quickstart.md`](quickstart.md).

This page holds only what can be read from the repository. Evidence from Slack, GitHub app settings,
Backstage and AWS belongs in the restricted location chosen in T002, not here: this repository is public.

## Phase 1: Setup

| Task | State | Note |
|---|---|---|
| T001 | Done | Python 3.14.6 in the Pipenv environment from the checked-in lock file, SAM CLI 1.174.1, Git. No dependency was added or changed. Before any change: `pipenv run test-unit` 1718 passed, 5 skipped; `pipenv run slack-app check` passed; `sam validate --lint` valid. |
| T002 | Open | Coordinating the operators and choosing where the evidence is kept is a person's work. The repository changes are prepared as one pull request so that the rename reaches `main` in one merge, with the deployment configuration and both app definitions together. The Slack workflow is not paused or changed. |

The AWS CLI is not installed where the repository changes were made, and no AWS, Slack, Backstage or
GitHub organization access was available there. Every task that needs one of those is marked open below.

## Phase 2: Baselines

**None of T003–T006 is complete.** Each needs a reading from a live service, taken before the old apps are
deleted. What follows is the part of each that the repository and its pipeline logs can answer, at commit
`7306d27` on `main`, before any rename change. It is a starting point for the operators' inventory and does
not replace it: the definition in the repository says what the pipeline asks for, not what is installed.

### T003: repository and catalog (open)

| Checked | Result |
|---|---|
| Canonical repository | GitHub answers for `ServerlessOpsIO/agent-franklloydwrite`, default branch `main`. A request under the former name is redirected. |
| Root component before the change | `component:default/agent-test-claude`, `spec.system: system:slack-ai-agent`, project slug `ServerlessOpsIO/agent-test-claude`. |
| Spec 003 resource before the change | `spec.system: slack-ai-agent`, `dependsOn: component:default/agent-test-claude`. |

Historical relationships, for the later no-diff check:

| File | Git blob | `spec.system` | `spec.dependsOn` |
|---|---|---|---|
| `specs/001-delegated-dev-persona/catalog-info.yaml` | `a9dcca04ef9618070ff3cf100a035b908024e7c7` | `slack-ai-agent` | `component:default/agent-test-claude` |
| `specs/002-speckit-implementation/catalog-info.yaml` | `99ee9b3cd3a0b4b2e04b9179d5fe0846496d5e13` | `slack-ai-agent` | `component:default/agent-test-claude` |

Still to confirm in Backstage: that `system:default/engineering-agents` exists and belongs to
`domain:default/platform`, and which registrations of the old component are current.

### T004: deployment account, stack and hostname (open)

| Checked | Result |
|---|---|
| Stack name | The deploy action names the stack `<repository>-<branch slug>`. After the repository rename `main` resolves to `agent-franklloydwrite-main` with no change in this repository. `samconfig.toml` is not what CI uses. |
| Account and region | `Main` deploys to the account in the `DEPLOYMENT_ACCOUNT_ID` secret, in the region the pipeline's environment gives. Neither is readable from here. |
| Hostname | `Hostname` in `cfn-parameters.json`, with the hosted zone from the SSM parameter `/org/dns/ZoneId`. Only the stack deployed from `main` with both Slack secrets creates the certificate, the custom domain and the DNS record. |
| Last deployments from `main` | Both failed: `5d03772` on 2026-12-07 and `2840c06` on 2026-12-10. The second tried to create `agent-testr-claude-main` and stopped because the custom domain `agent-test-claude.sandbox.serverlessops.io` already belongs to another stack in that account. The new stack was rolled back and deleted. |

So `agent-franklloydwrite-main` has not been deployed yet, and a stack that holds the old hostname was
still present in the deployment account on 2026-12-10. The new hostname does not collide with it, but the
owner of that account should confirm what that stack is before the first deployment, and that nothing
already holds `agent-franklloydwrite.sandbox.serverlessops.io`.

### T005: Slack app (open)

The tracked definition, which the `Slack app` workflow applied to the recorded app on a schedule, last
successfully on 2026-12-09:

| Field | Value before the change |
|---|---|
| App name and bot display name | `TESTr-Claude` |
| Bot scopes | `app_mentions:read`, `chat:write`, `im:history`, `channels:history`, `groups:history`, `reactions:write`, `users:read`, `files:write` |
| Bot events | `app_mention`, `message.im`, `message.channels`, `message.groups` |
| Event address | `https://agent-test-claude.sandbox.serverlessops.io/slack/events` |
| Other settings | Messages tab on, home tab off, socket mode off, token rotation off, not org-deployed |

Still to record from Slack before deletion: the app and bot IDs, the scopes actually installed, who can
use the app, and the event subscription's verification state.

### T006: GitHub apps (open)

The two tracked definitions:

| Definition | Name | Permissions | Events | Webhook | Project link |
|---|---|---|---|---|---|
| `apps/github/manifest.json` | `TESTr-Claude` | contents write, pull requests write, metadata read | none | not active | `https://github.com/ServerlessOpsIO/agent-test-claude` |
| `apps/github/implementation-manifest.json` | `TESTr-Claude Implementer` | contents write, pull requests write, issues write, checks read, statuses read, metadata read | none | not active | `https://github.com/ServerlessOpsIO/agent-testr-claude` |

A manifest is used once, to create an app. It does not show what an app has since been granted, where it
is installed, or whether other agent apps exist. Still to record from GitHub before deletion: every agent
app and installation with its IDs, owner, granted permissions, repository selection and project links.

## Phases 3 to 5: what changed in the repository

| Phase | Done | Open, and why |
|---|---|---|
| 3, documentation and catalog | T007–T010 | T011–T013: refreshing Backstage, publishing TechDocs under the new key and checking the published pages come after the merge, and need the catalog's owner. |
| 4, Slack and deployment | T014–T019 | T020–T023: the merge, the first deployment, the new Slack app and the reply to an existing user are operators' steps. |
| 5, GitHub apps | T024–T027 | T028–T029: creating and installing the apps, and checking their listings, are the owners' steps. |

### T019 and T027: the combined candidate

Run at commit `90bd708`, which holds every repository change of the rename.

| Command | Result |
|---|---|
| `pipenv run test-unit` | 1718 passed, 5 skipped, as before the change |
| `pipenv run slack-app check` | The app definition passed the offline check |
| `pipenv run github-app manifest` | Prints the primary manifest, named `FrankLloydWrite` |
| `python3 -m json.tool apps/github/implementation-manifest.json` | Parses; named `FrankLloydWrite Implementer` |
| `sam validate --lint`, `cfn-lint template.yaml` | Valid, no findings |

The built Slack manifest names the app and its bot `FrankLloydWrite` and sends events to
`https://agent-franklloydwrite.sandbox.serverlessops.io/slack/events`. Its scopes and events are those in
the T005 table above, unchanged.

Both GitHub manifests differ from `main` in the name and the two links only. Each link is
`https://github.com/ServerlessOpsIO/agent-franklloydwrite`. Permissions and events are those in the T006
table above, and both webhooks are still inactive.

`cfn-parameters.json` and `cfn-tags.json`, resolved as the deploy action resolves them for `main`, give
domain `platform`, system `engineering-agents`, component `agent-franklloydwrite`, runtime name
`agent_franklloydwrite_main` and hostname `agent-franklloydwrite.sandbox.serverlessops.io`.

The comparison T019 asks for is against the T005 inventory. That inventory is not taken yet, so the
comparison here is against the tracked definition. It has to be repeated against what Slack shows.
