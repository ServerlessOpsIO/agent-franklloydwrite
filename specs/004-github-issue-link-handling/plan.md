# Implementation Plan: GitHub Issue Link Handling

**Branch**: `bug/004-github-issue-link-handling` | **Date**: 2026-12-19 | **Spec**: [GitHub Issue Link Handling](spec.md)

**Input**: `specs/004-github-issue-link-handling/spec.md`

## Summary

Fix Slack assignment intake so a verified current message can select one GitHub issue from a pasted, Slack-wrapped, or labeled issue URL or unlinked `owner/repo#number`. Use link destinations rather than labels, deduplicate by issue identity, and reject missing or ambiguous targets before any GitHub read. Remove direct spec assignment while retaining internal issue-to-spec resolution and existing consent. For a unique approved candidate, confirm it opens via the existing read-only App before resolving the spec and applying the existing readiness and ownership gates.

## Technical Context

**Language/Version**: Python 3.14 (`Pipfile`, `template.yaml`)  
**Primary Dependencies**: Existing Slack Events API and `slack-sdk`, AWS Lambda/SQS and Bedrock AgentCore, GitHub REST via the existing GitHub App transport; standard library for parsing. No new packages.  
**Storage**: Existing Slack queue and workflow run store; neither schema changes. Candidate spans and lookup outcomes are transient.  
**Testing**: pytest with existing fake Slack/GitHub and run-store fixtures; Slack sandbox smoke validation.  
**Target Platform**: Existing AWS Lambda ingress/worker and Linux AgentCore runtime; existing scheduled workflow starts work.  
**Project Type**: Event-driven Slack app with a GitHub-backed spec implementation workflow.  
**Performance Goals**: Bounded local scan of one message, zero GitHub requests for zero/multiple candidates, no per-candidate probing; one targeted issue-open preflight for a uniquely selected approved issue before existing discovery. No new latency SLA.  
**Constraints**: Verified sender and signed authored body, repository allowlist, app's read-only conversational access and unchanged runner gates; never fetch the supplied URL itself or log raw Slack text or GitHub errors. No broadened permissions, prompt-based assignment, or automatic retry.  
**Scale/Scope**: One Slack message selects at most one issue; 9 functional requirements and 6 measurable outcomes. No changes to GitHub publishing, Slack scopes, run schema, scheduled execution or review lifecycle.

## Constitution Check

- **Pre-research — PASS (no ratified gates):** `.specify/memory/constitution.md` contains placeholders and illustrative comments only. No enforceable principles or waivers are recorded.
- **Post-design — PASS:** Design uses current trust, storage, test and delivery boundaries; introduces no package, service or permission expansion; leaves the existing pairing and consent gates in place. No constitutional exceptions to justify. The [contract](contracts/slack-work-request.md) and [quickstart](quickstart.md) cover all stated acceptance outcomes.

## Project Structure

### Documentation (this feature)

```text
specs/004-github-issue-link-handling/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/
│   └── slack-work-request.md
└── quickstart.md
```

Task generation is a separate step; no `tasks.md` is produced by this plan.

### Source Code (repository root)

```text
src/
├── handlers/ReceiveSlackEvent/function.py       # verify authored vs. structured share content at ingress
├── handlers/AnswerSlackMessage/function.py      # preserve current authored body through origin.said
├── agent/
│   ├── implementation.py                       # verified body-only assignment route
│   └── persona.md                              # active issue-only guidance
└── common/common/
    ├── github/app.py                           # preserve explicit temporary response evidence during App setup
    └── spec_implementation/
        ├── resolve.py                           # shared intent, pure candidate extraction, existing pair resolution
        ├── github.py                            # repo-scoped read and sanitized failure classification
        ├── start.py                             # early cardinality gate, issue open and unchanged downstream gates
        ├── wording.py                           # neutral open failure and issue-only guidance
        └── README.md                            # current workflow documentation

tests/unit/
├── handlers/{ReceiveSlackEvent,AnswerSlackMessage}/
├── common/test_agentcore.py
├── test_github_app.py
└── spec_implementation/                        # entry, route, start scenarios and GitHub transport
```

**Structure Decision**: Keep selection and its coordinator in `common.spec_implementation`; reuse the Slack worker-to-agent `said` path. Constrain Slack ingress changes to provenance corrections supported by fixtures, if needed. Update live user guidance in the handbook alongside the persona and workflow README, leaving prior feature records intact.

## Phase 0 — Research

[Research decisions R1–R5](research.md) cover request intent and provenance, parsing, backward compatibility, issue failure classification and validation. No unresolved technical clarifications.

## Phase 1 — Design and implementation handoff

1. **Route the current Slack body (FR-001, FR-009).** Share the work-request introducer check in `resolve` and the agent route; support the acceptance phrase `Please work on` and the current `sdd-implement` command. Verify `origin.said` remains current authored text only, including on structured shares. For assignment require verified `said`; a prompt fallback must not start work. Leave ordinary conversation and confirmation paths separate.
2. **Extract issue candidates locally (FR-001–FR-006, FR-008).** Consume Slack link spans without interpreting display text. Validate unwrapped URLs and shorthand in the remaining body; canonicalize keys across presentations. Return missing/ambiguous outcomes for zero/many candidates before repository access. Remove spec assignment parsing and advertised syntax, not stored spec keys, explicit pairing or override/resume phrases.
3. **Open the selected issue through the approved GitHub App (FR-007).** After authorization and repository approval, perform a targeted `GitHub.issue` read and verify a readable non-PR issue object with a positive integer `id` and a positive integer `number` matching the request. A missing `id` gets the neutral could-not-open reply. Carry explicit temporary-response evidence narrowly from transport to issue-open reply; keep generic transport failure neutral. Fail without creating a run if the issue cannot be opened, and never reinterpret a failed read as proof of absence. On success continue the existing fail-closed pair scan and pinned `main`/plan/ownership checks; keep existing scheduled start semantics.
4. **Protect the cutover with regressions (SC-001–SC-006).** Add parser, ingress provenance and signed-route/fake-GitHub assertions. Replace prior tests that start with `SPEC_REQUEST` with valid issue requests or explicit internal spec/confirmation tests, depending on purpose; retain a regression proving the removed syntax no longer starts work. Ensure no behavior drift in duplicate handling, consent or runner dispatch. Run the [quickstart](quickstart.md) after implementation.

Phase 1 artifacts: [data model](data-model.md), [Slack work-request contract](contracts/slack-work-request.md), and [quickstart validation guide](quickstart.md).
