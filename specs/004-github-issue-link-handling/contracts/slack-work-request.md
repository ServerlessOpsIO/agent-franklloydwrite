# Contract: Assign Work from Slack with One GitHub Issue

> **Replaced, except where noted.** [Spec 008](../../008-sdd-implement-skill/contracts/skill-and-tools.md) replaces the request format on this page: the agent reads the message and hands one issue over. What happens when the issue does not open (FR-007) stays, as spec 007 amended it.

This supersedes new-assignment input forms in [feature 002's contract](../../002-speckit-implementation/contracts/sdd-implement.md). The existing workflow enablement, verified-requester and repository restrictions, spec pairing, consent and execution gates still apply. There is no new endpoint or Slack command registration.

## Request body

Start the current Slack message with `Please work on` (case-insensitive) or the existing `sdd-implement` command, followed by a word boundary at whitespace or end of message. The rest of the message can contain surrounding prose. An app mention stripped by the worker does not affect the introducer. A link alone or an issue mentioned in ordinary conversation is not assignment intent.

| Supported presentation | Example in the request body | Selection |
|---|---|---|
| Labeled Slack link | `<https://github.com/example/project/issues/42\|Fix the typo>` | `example/project#42` |
| Linked display URL | `<https://github.com/example/project/issues/42\|https://github.com/example/project/issues/99>` | `example/project#42` only |
| Unlabeled URL | `https://github.com/example/project/issues/42`, `<https://github.com/example/project/issues/42>`, or `&lt;https://github.com/example/project/issues/42&gt;` | `example/project#42` |
| Linked display shorthand | `<https://github.com/example/project/issues/42\|example/project#99>` | `example/project#42` only |
| Unlinked shorthand | `example/project#42` | `example/project#42` |

The backslash before `|` in the table is Markdown table escaping, not Slack input. Link destination always wins; a pull request or non-issue destination never falls back to a label. URLs require HTTPS and exact `github.com` authority without credentials or an alternate port, plus exactly `/<owner>/<repo>/issues/<number>` with at most one final slash. Query and fragment do not change selection; an extra path segment is not an issue reference. Owner and repo use existing GitHub slug bounds, no `.` or `..` repository; number is positive ASCII decimal in the existing 1–10 digit, no-leading-zero form. Repository names compare case-insensitively. A bare `#42`, repository page, pull URL, or direct spec path is not a work target. A GitHub `/issues/` URL that returns a PR is refused at the issue-open step.

For a bare URL, accept a sentence-ending period after an otherwise valid issue URL: `Please work on https://github.com/example/project/issues/42.` selects issue 42. Reject `https://github.com/example/project/issues/42.extra` as an invalid path; do not recover issue 42 from its prefix.

For unlinked shorthand, `example/project#42`, `example/project#42.`, `example/project#42. extra`, and `example/project#42.extra` all select issue 42. A period after the issue number can separate sentences even without a space. Do not count `example/project#42extra` as a reference. This shorthand rule does not change the bare URL rule above.

Use only the current user's authored body and its link destinations, not generated previews or attachments, the contents of native forwards/shares, thread history, or separately constructed prompt text. Count distinct supported references before checking permissions on any repository or looking up any candidate on GitHub.

## Replies and effects

| Condition for a verified work request | Observable outcome | Side effects |
|---|---|---|
| No supported issue, including a spec-only request | Ask for a GitHub issue link or `owner/repo#number`. | No GitHub lookup, run, or start. |
| More than one distinct issue, even if one is inaccessible or unapproved | Ask the sender to specify one GitHub issue. | No GitHub lookup, run, or start. |
| Exactly one issue plus ignored material, or repeated presentations of one issue | Select that issue only; continue through existing approval and gates. | No second selection or extra run due to a duplicate. |
| Exactly one issue in a repository not approved here | Do not open the issue. Say the deployment cannot work on the supplied issue/repo without claiming whether the issue exists. | No GitHub lookup, run, or start. |
| Approved issue cannot be opened; GitHub explicitly indicates a temporary failure | Say the supplied issue could not be opened and suggest retrying later. | Read attempt only; no run, GitHub write, or runner start. |
| Approved issue cannot be opened; no explicit temporary GitHub response | Say the supplied issue could not be opened without claiming whether it exists; do not suggest retry on this basis. | Read attempt only; no run, GitHub write, or runner start. |
| Approved issue opens | Continue existing pair resolution and readiness/consent flow, which can still block; describe work as queued rather than started until the existing start evidence exists. | Existing workflow only. |

Override/resume phrases may still name the spec of an already identified run; neither is a means of assigning new work. Replies are defined by meaning, not exact wording.
