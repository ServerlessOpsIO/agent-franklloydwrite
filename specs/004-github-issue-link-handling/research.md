# Research: GitHub Issue Link Handling

**Date**: 2026-12-19 | **Spec**: [GitHub Issue Link Handling](spec.md)

The constitution file is an unfilled template; no ratified gate blocks research. Findings below are based on repository inspection. No research-agent tool was available, so the research was performed directly.

## R1. Work-request routing and trusted body (FR-001, FR-005, FR-009)

- **Decision:** Recognize `Please work on` (case-insensitive, whole leading phrase) as an assignment introducer and retain the existing leading `sdd-implement` command. Share the same intent check between agent routing and workflow handling; scan only the rest of that same message. For Slack side effects require the verified assertion's non-null `said`; never use the assembled prompt as a fallback for assignment. An unsigned prompt can at most trigger the existing verification refusal.
- **Rationale:** US1 explicitly uses that phrasing. `ReceiveSlackEvent` queues the current event's `text`, not attachments or nested messages; `AnswerSlackMessage` sends mention-stripped current words separately as `origin.said`, before name substitution and prompt/context assembly. `src/agent/implementation.py` already routes before the model but currently allows a prompt fallback. Keep the current message boundary: top-level authored commentary only, not preview/attachment content, nested forwarded/shared content, or thread history. Verify with representative Events API fixtures; if ingress needs to distinguish a structured share from top-level authored text, do so at ingress using Slack structure, never by scanning nested payloads or guessing from prose.
- **Alternatives considered:** Command-only intake would miss US1; classifying arbitrary prose or asking the model to extract the target would broaden authority and risk using the wrong source; flattening Slack payloads would erase provenance.

## R2. Parsing and identity normalization (FR-001–FR-004, FR-006, FR-008)

- **Decision:** Use a pure standard-library extractor that consumes Slack link tokens before scanning for naked HTTPS URLs and shorthand. Treat labels as opaque even when a destination fails validation. Recognize literal and entity angle wrappers with one layer of decoding; parse URLs structurally and require the exact GitHub host and complete issue path. Do not scan URL internals again for shorthand. Deduplicate by case-insensitive owner/repository and integer issue number, ignoring one trailing slash, query and fragment. Preserve the existing owner/repo and issue-number bounds, and allow a sentence-ending period after an otherwise valid bare issue URL (`/issues/42.`), but do not shorten extra path text such as `/issues/42.extra` into a match.
- **Rationale:** `resolve.plain` and the exact `ISSUE_FORM` currently recognize only one literal link form and cannot report distinct targets. Span-based extraction preserves destination precedence and supports duplicate and unrelated-link cases without new dependencies or network calls.
- **Alternatives considered:** One regex over flattened text can match labels or URL substrings; fetching destinations to decide ambiguity violates FR-006; a general Markdown parser adds a dependency and is unnecessary for Slack wire-format links.

## R3. Assignment versus existing spec resolution (FR-005, FR-006)

- **Decision:** Remove direct spec syntax from new assignment parsing and help, not from authorized override/resume confirmations or internal spec association. Report zero or multiple distinct issue candidates before repository approval/lookup; only one candidate enters the existing approval and resolution path. Keep the existing repository-spec `Request` representation for confirmation, separate from issue-only assignment parsing, and disallow spec-only input at the new-work entry.
- **Rationale:** `resolve.py` supports both exact forms today, and `start.Workflow.confirm` uses an existing spec key and rechecks current evidence. The issue still resolves to a spec on pinned `main` via explicit, consistent references. Removing that internal path or loosening consent would change already authorized runs, not just assignment.
- **Alternatives considered:** Deleting all spec-based resolution would break consent; using a user-named spec as a hint or fallback would contradict FR-005. Keeping both assignment forms for backward compatibility would preserve the bug.

## R4. Issue accessibility and failure evidence (FR-007)

- **Decision:** After unique selection and existing authorization/approval, open the selected issue with a read-only repo-scoped `GitHub.issue(number)` preflight before the wider pair scan. Treat absent, refused, malformed, or PR-shaped results as not opened; keep output neutral without an existence claim. Carry an additive explicit temporary-response flag from the GitHub transport to the issue-open boundary (rate limiting as detected by the existing status/header predicate, or server 5xx). Propagate that evidence through installation/token setup failures as well as the issue GET; generic `unavailable`, local deadlines and no-response timeouts do not qualify. Do not automatically retry or launch work. If subsequent resolution finds the selected issue unavailable/absent, fail closed and do not claim it does not exist; retain current blockers for later non-issue steps.
- **Rationale:** The existing workflow walks issues and spec files before proving the selected issue is openable, and can expose `issue_not_found` wording. `common.github.app` and workflow `github.py` collapse distinct failure causes into `unavailable`; `retry_after` alone misses explicit failures without that header. The read preflight adds a bounded issue lookup and avoids broad reads when the issue cannot be opened.
- **Alternatives considered:** Retrying on every `unavailable` invents a GitHub signal; relying on list exclusion cannot distinguish a PR, hidden issue or failed read; following a supplied URL is unnecessary because the existing App builds its own endpoint.

## R5. Validation and rollout (SC-001–SC-006)

- **Decision:** Layer pytest parser cases, Slack ingress/worker provenance fixtures, signed agent-route/transport tests with the repository's fake GitHub, and a disposable Slack workspace smoke run for the five user inputs. Assert reads, run persistence, writes and runner calls (or their absence), not just response text. Update current persona/help and handbook guidance; mark the changed entry contract as superseding only the assignment forms in feature 002 rather than editing historical specs.
- **Rationale:** Existing `test_route.py`, `test_entry_contract.py` and `test_start_scenarios.py` cover the workflow boundary, while Slack handler tests can establish which text is actually signed. Reuse deployment wiring, established app permissions, and existing test dependencies.
- **Alternatives considered:** Slack-only testing cannot reliably induce temporary GitHub failures or prove lookup ordering; isolated parser tests miss misrouting and accidental starts.

**Resolution:** No outstanding technical clarifications. R1–R5 document the design choices needed for implementation.
