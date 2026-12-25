# Implementation Plan: Single GitHub App

**Branch**: `feature/005-single-github-app` | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

## Summary

Use the existing GitHub App credential pair and key store for document publishing and authorized spec implementation. Remove the implementation-only inputs and wiring; combine the two registration manifests into the existing supported manifest while keeping each token profile, repository scope, and failure behavior unchanged. Keep implementation off by default and preserve its authorization and runner isolation.

## Technical Context

**Language/Version**: Python 3.14; AWS SAM/CloudFormation YAML and GitHub App manifest JSON.  
**Primary Dependencies**: Existing GitHub App REST transport and signing libraries (PyJWT, cryptography), boto3/Secrets Manager, AgentCore Runtime, AWS Lambda and Fargate; no new dependencies.  
**Storage**: Existing `GitHubAppKeyStore` secret. No changes to implementation DynamoDB records or S3 artifacts.  
**Testing**: Pipenv/pytest with fake GitHub, tag-aware template tests, workflow and runner regressions, `sam validate --lint`, opt-in staging smoke tests.  
**Target Platform**: Existing AWS deployment with Linux containers, Lambda, AWS Secrets Manager and GitHub.com.  
**Project Type**: Slack-facing agent service with a deployment configuration interface, GitHub integration and an isolated worker.  
**Performance Goals**: No new latency or throughput requirement; keep existing token lifetimes, cache behavior and polling.  
**Constraints**: `NoEcho` and existing key transport/secret protection; explicit repository-bounded tokens; existing authorization, opt-in prerequisites, denied-action handling and protected paths; no GitHub App credentials in runner.  
**Scale/Scope**: One App and one pair per deployment; one supported registration manifest and three existing App-token profiles. No new endpoint, runner capability, data migration or compatibility alias.

## Constitution Check

- **Before research:** Pass. `.specify/memory/constitution.md` is an unfilled template with no ratified project principles or actionable gates. The specification's authorization, isolation and validation requirements still apply.
- **After design:** Pass. The design reuses the existing transport, credential resource and CI mapping, keeps explicit token narrowing and all non-credential gates, and includes local and staging verification. No constitution violation or exception identified. Staging evidence is a later rollout requirement, not a completed design check.

## Project Structure

### Documentation (this feature)

```text
specs/005-single-github-app/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/
│   └── github-app.md
└── quickstart.md
```

### Source Code (repository root)

```text
apps/github/                                # keep manifest.json; remove implementation-manifest.json
scripts/github_app_setup.py                 # existing default registration path; verify CLI behavior
cfn-parameters.json                         # existing shared mapping; no opt-in change
template.yaml                               # parameters, condition, secret/env/IAM bindings
src/
├── agent/                                  # existing publishing and implementation-read composition
├── common/common/github/                   # existing shared env resolution and publishing token transport
├── common/common/spec_implementation/       # implementation transport and operator README
├── handlers/FollowSpecImplementation/       # existing coordinator factory, both Lambda deployments
└── spec_runner/                            # no credential or capability change
docs/handbook/                              # active configuration, architecture and GitHub guidance
tests/unit/                                 # app setup, publishing, spec_implementation and spec_runner tests
```

**Structure Decision**: Change the existing SAM deployment and Python integration in place. No shared service, new package, or public endpoint is needed. Configuration consolidation does not replace the distinct token profiles or change anonymous public reading.

## Phase 0: Research

[Research](research.md) records five decisions on shared configuration, runtime IAM and credential boundaries, registration versus token scopes, unchanged failure/cutover behavior, and acceptance evidence. No unresolved design clarification remains. Live permission approval and staging access are operational prerequisites, not design unknowns.

## Phase 1: Design and implementation approach

1. **Rebind deployment checks and secrets (FR-001, FR-003, FR-004).** Replace the credential-only `PublishToGitHub` predicate with `GitHubAppConfigured` (same two non-empty checks). Use the predicate for the agent credential bindings and in `ImplementSpecs` alongside enable flag, configured repositories and runner tag. Keep `GitHubAppKeyStore` with the current logical ID and `NoEcho` input. Remove both retired parameters and the implementation-only key store. Use shared environment names and exact-resource secret policies for the agent and both coordinator Lambdas. Remove the agent's duplicate GitHub key grant and leave its ingress secret grant guarded by `ImplementSpecs`. Do not add App key access to Slack functions, runner tasks, roles or job overrides.
2. **Reuse credential lookup, not a broader token (FR-002, FR-004, FR-005).** In `src/common/common/spec_implementation/github.py`, inherit the shared `App` credential resolution and retain both `ImplementationApp` and `ReadingApp` permission overrides. Verify the implementation read path in the agent and both coordinator deployments alongside publishing. Preserve requester/allowlist enforcement, denial semantics and bot ownership/readiness/correction logic. No migration for old runs; none exist under the retired App.
3. **Update registration and operator surfaces (FR-001, FR-006).** Make `apps/github/manifest.json` request the union shown in the [contract](contracts/github-app.md), keeping registration identity and webhook behavior; remove the second manifest. Keep the setup CLI default and CI variable/secret mapping. Update `docs/handbook/03-configuration.md`, `04-architecture.md`, `11-github.md` and the implementation operator README; review `02-creating-a-component.md` and other active references. Explain existing-App permission approval, selected repositories, token differences, credential removal affecting both paths, rotation/smoke checks, and implementation-only opt-out. Treat prior specs and validation records as historical; current operator guidance must explain how to apply the existing rollout gate using the shared App.
4. **Prove equivalence and rollout (SC-001–SC-003).** In `test_infrastructure.py`, replace the old credential assertions with shared checks and independent missing-field cases; verify same secret references, unchanged gates, no retired wiring and no runner access. In app setup/transport/route tests, replace old manifest assertions with exact union and pin exact permission payloads for all three profiles and single-repository scope, exercising shared default credential resolution, not only explicit test injections. Use existing integration-style tests plus targeted denial cases where coverage is missing; keep failure, correction and authorization regressions. Run the [quickstart](quickstart.md) locally and later in staging (one App-backed publication and one authorized implementation through ready-for-review). Record sanitized results for single-App feature acceptance. Track the remaining live evidence for [T032](../002-speckit-implementation/validation.md#staging-verification) separately as a release activity using the shared App. Existing staging prerequisites remain in force, and production opt-in remains blocked until T032 passes. The two feature smoke checks do not close T032.

The [data model](data-model.md) describes deploy-time states and the unchanged persistence boundary. The [contract](contracts/github-app.md) defines the public configuration and permission behavior. Task decomposition and implementation follow in a later step.
