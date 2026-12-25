# Implementation Plan: Use GitHub App Access

**Branch**: `feature/007-use-github-app-access` | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

**Input**: `specs/007-use-github-app-access/spec.md`

## Summary

Replace the two implementation allowlists with existing verified Slack workspace membership for admission and the existing GitHub App's installation and grants for repository access. Carry the exact `owner/repo` through read-only admission and the scheduled AgentCore worker. Keep requester confirmation and GitHub correction authority separate. Report the queued start on both Slack and GitHub without claiming work started when the required issue comment cannot be confirmed. Keep the existing isolated execution, publication and readiness workflow; a successful fresh run leaves one open, unmerged PR.

## Technical Context

**Language/Version**: Python 3.14; AWS SAM/CloudFormation YAML.  
**Primary Dependencies**: Existing Slack Events/API and signed ingress, GitHub REST and shared App transport (PyJWT and cryptography), boto3/DynamoDB/Secrets Manager, Bedrock AgentCore and existing isolated executor; no new dependencies.  
**Storage**: Existing DynamoDB run/intent records and due index, existing secret stores, and GitHub issue/PR artifacts; no table migration.  
**Testing**: pytest via Pipenv, current Slack/GitHub/clock/store fakes, SAM template lint and disposable Slack-connected staging acceptance.  
**Target Platform**: AWS SAM-hosted Slack Lambda ingress and AgentCore Linux arm64 runtime, with the existing signed scheduled wake-up.  
**Project Type**: Serverless Slack agent with a mediated GitHub workflow.  
**Performance Goals**: Preserve read-only conversational admission, current API deadlines, bounded paging and wake-up limits; no installation-wide repository enumeration or additional runtime service. No new latency SLA specified.  
**Constraints**: No broader credentials, new App grants, unverified admission, protection/Plan/check bypass, or merge. Preserve document publishing, execution isolation, duplicate/resume semantics and sanitized outcomes.  
**Scale/Scope**: One verified connected-workspace request and one target repository/issue per admission, subject to existing concurrency and lifecycle bounds. Deployment, ingress authorization, transport targeting, blocker classification and start reporting only; no new public endpoint or identity-linking flow.

## Constitution Check

**Before research — PASS (no project-specific gates)**: `.specify/memory/constitution.md` is an unratified placeholder template; it establishes no enforceable project principles. Treat FR-001–FR-006 as design gates; plan no new credentials, public entry points, dependencies or storage infrastructure.

**After design — PASS**: The [access and reporting contract](contracts/slack-github-implementation.md) and [data model](data-model.md) retain signed ingress, scoped App access, principal-bound consent, independent GitHub correction authorization, existing protected publication and readiness checks, and the required start-comment gate. The [quickstart](quickstart.md) maps verification to all three success criteria. These are design checks only; implementation and live validation are still pending. No justified violations or unresolved design clarifications.

## Project Structure

### Documentation (this feature)

```text
specs/007-use-github-app-access/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
└── contracts/
    └── slack-github-implementation.md
```

### Source Code (repository root; planned touchpoints)

```text
template.yaml
docs/handbook/{03-configuration,11-github}.md
src/
├── agent/implementation.py
├── common/common/
│   ├── github/app.py
│   └── spec_implementation/
│       ├── README.md
│       ├── identity.py, start.py, state.py, review.py
│       ├── github.py, resolve.py, evidence.py, dispatch.py
│       ├── journal.py, notices.py, wording.py
│       └── exchange.py, delivery.py, checks.py, watch.py
│           (audit required operations and denial handling)
└── handlers/{ReceiveSlackEvent,AnswerSlackMessage}/function.py
    (preserve existing boundary and cover it in regressions)
tests/unit/
├── spec_implementation/
├── handlers/{ReceiveSlackEvent,AnswerSlackMessage}/
├── test_github_app.py
└── test_publishing.py
```

**Structure Decision**: Extend existing coordinator, ingress and App transport seams in place. Keep App credentials and all GitHub mutations in the trusted runtime; a repository attempt still receives only the checkout and its existing constrained inputs. No new runner, auth service, migration job or storage resource.

## Phase 0 — Research

[research.md](research.md) records five decisions: Slack identity, exact App installation routing, denial classification, queue milestone timing and deployment compatibility. Repo inspection resolved the design unknowns; live service behavior is a validation item, not a planning result.

## Phase 1 — Design and Implementation Sequence

1. **Decouple enablement and Slack eligibility (FR-001, FR-002, FR-004).** In `template.yaml`, keep feature-on and App-configured conditions and existing Slack-specific conditions, but remove list presence and both runtime environment variables from wiring. Retain deprecated inert parameters for existing deployment overrides. In `identity.py` and `implementation.py`, verify the Slack-only assertion and signed own words without list lookup; preserve upstream Slack checks and deterministic routing, separate signed worker wake-up, and no model authority to start work. In `start.py`, compare confirmations against the stored principal as before; preserve an existing verified GitHub ID only for the same principal and generation. In `review.py`, make the requester exception require a positive explicit match and leave existing role/reviewer checks intact.
2. **Target exact repository with scoped App access (FR-002, FR-003).** Pass the parsed full slug, or the stored canonical slug for worker activity, through the implementation App adapter and scoped repository handle. Use GitHub's repository installation endpoint and explicit repository scope, with the existing read and implementation permission profiles. Separate caches by full normalized target and profile; audit PR head filters, canonical metadata, stored repository ID checks, and all call sites that currently use `app.org`. Fail closed on inconsistent target identity or access; do not follow redirects or try a different credential. Preserve `GitHubOrg` and publisher behavior outside implementation.
3. **Stop and report access blockers without overriding safeguards (FR-003, FR-004).** Preserve the single initial issue-open gate and generic refusal for inaccessible/nonexistent issues. Carry definitive access failures through required reads/writes and worker dispatch to sanitized blocker responses; audit Plan evidence and optional reads so a required access denial cannot be interpreted as missing data or overrideable consent. Preserve existing transient backoff and uncertain-write reconciliation at the original scope. No state or GitHub writes merely to discover access, no readiness/completion on blocked progress, and no undo of previously confirmed changes.
4. **Align both start surfaces and preserve delivery (FR-005, FR-006).** Keep a durable queue acknowledgment distinct from the Slack start signal. Reuse `journal.START`; confirm it before launching the attempt and before sending the Slack milestone. Use the existing notice model to make the confirmed start repeat-safe and handle delivery outcomes; rely on the saved Slack destination, independent of `Workflow.invoked`. After the issue comment is confirmed, allow implementation and normal completion even if Slack start-notice delivery is uncertain or retries are exhausted. Keep the notice outcome separate from the run outcome and do not claim unconfirmed delivery. Preserve existing queued worker preflight, branch ownership, resume, publication and readiness logic, including protected paths, no merge and one open PR for fresh success.
5. **Validate then roll out.** Update the implementation README and operator docs to explain the expanded admission population, all App installations as scope, and removal of legacy overrides from normal config. Operators must review connected workspace membership and existing App installation coverage before upgrading an enabled deployment. Exercise the fake and staging matrix in [quickstart.md](quickstart.md); deployment readiness requires successful fresh evidence without lists, unchanged behavior with contradictory values, and zero fallback/bypass/false completion in blocked cases. No tasks file is generated in this planning step.

## Complexity Tracking

Not applicable; no constitution violations.
