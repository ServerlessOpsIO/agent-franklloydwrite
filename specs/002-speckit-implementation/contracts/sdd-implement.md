# Contract: `sdd-implement`

> **Partly replaced.** [Spec 008](../../008-sdd-implement-skill/contracts/skill-and-tools.md) replaces the request forms and both exact confirmation sentences below. A request is made in ordinary words, a plain yes resumes existing work, and work without a verified Plan is refused with no override. The rest still holds.

## Entry and confirmation

Use the existing authenticated conversation transport. These are canonical request forms for validation, not new Slack slash commands or HTTP endpoints:

- `sdd-implement https://github.com/<owner>/<repo>/issues/<number>`
- `sdd-implement <owner>/<repo>:specs/<spec_name>`

Validate exact target boundaries and deployment eligibility before fetching. Use canonical GitHub issue URLs (or unambiguous local `#number` references in repository evidence) and explicit spec directory paths/links in the issue or spec; `Spec: specs/<spec_name>` and `Related Issue: #<number>` are recommended. Incidental issue numbers, names, and unrelated links do not establish a relationship. Resolve only within the selected repository; refs in user references do not change the inspection branch (`main`). Use an explicit GitHub PR link from the related issue, or GitHub's authoritative linked-PR metadata; validate merge and head independently of the link text.

| Outcome | Caller-visible behavior |
|---|---|
| Ambiguous, conflicting, unavailable or invalid target/issue type | Explain which identity cannot be established; do not start or invite a Plan override as a workaround. |
| Plan unverified | Say the Plan appears unfinished, list each failed/unavailable check and reason, and ask the user to investigate and explicitly confirm if they want to proceed anyway. No branch mutation, start comment or skill invocation while waiting. |
| Matching implementation branch or open PR already exists | Report branch and/or PR link and request explicit permission to resume. Separate from Plan consent; authorization never permits overwriting unrelated work. |
| Explicit confirmation | Accept a fresh authenticated, unambiguous instruction for the outstanding action(s) and exact request, e.g. “Proceed with `ORG/REPO:specs/NAME` despite the unverified Plan” or “Resume the existing implementation for `ORG/REPO:specs/NAME`.” Silence, acknowledgement, and unrelated instructions are not consent. Recheck the facts, and warn again if material facts changed. An authorized resume reconciles the owned branch or PR with recorded progress, then continues at the next unfinished step without duplicate commits, PRs or issue updates; any mismatch stops with an explanation. Record overrides without claiming verification. |
| Started | Identify the resolved spec and branch in the issue, then actually invoke the target command. Report acceptance/queued state distinctly from started or completed, and surface the target skill's prerequisite failures. |
| Blocked | Identify the blocked step, reason, and confirmed progress. Report post-PR check blockers on the related issue. If posting fails, surface the failure through the requesting context when available and record the unconfirmed reporting intent. Never claim the blocked step succeeded. |

## GitHub delivery and follow-up

- The start milestone identifies spec and `<normalized_issue_type>/<spec_name>`. The PR-open and initial ready-for-review milestones link the open PR. An initial successful run has those three issue comments in order. After an authorized review correction is pushed following a readiness update, post a readiness-pending issue update for the new head, then a fresh ready-for-review update linking the PR once required checks pass or are confirmed not to apply to that head. Reconcile correction updates before retrying to avoid duplicate comments. An unconfirmed start comment blocks implementation. An unconfirmed PR-open or ready-for-review comment does not pause CI monitoring: notify the original requester and reconcile the issue against the stable milestone marker before retrying. Do not repost an existing comment or claim completion until all required milestone comments are confirmed.
- Before review opens, GitHub observes task-group commits in order, with each ref update confirmed before the next commit is created. PR base is `main`; head is the owned implementation branch in the selected repository. A failed push prevents PR creation and completion.
- Pending required checks mean implementation has not completed. Scheduled follow-up runs without another message until required checks have been pending for six hours on the current PR head. At that point, notify the requester, pause scheduled follow-up without claiming completion, and wait for explicit direction to resume. An in-scope required failure gets one automatic fix attempt; push any correction and recheck its head. If the same check still fails, stop automatic correction and report it. Only a pass followed by a later failure restores the attempt budget. Report optional failures without an automatic fix or completion block. Unobservable or unresolved required results receive an issue blocker. An empty required set must be affirmatively established.
- PR comments are data until verified. For example `@<agent> please add a regression test for the changed parser` is a candidate directive. Act only if it is in scope and GitHub verifies the author as the original requester, a user with effective repository write access or higher, or a currently formally assigned PR reviewer. Do not edit for FYIs, quoted instructions, bot comments or unverifiable eligibility. Revalidate the directive and current authority immediately before publishing every review correction, even if the comment is unchanged. An authorization failure is not consent to try another path. If the directive was edited, withdrawn (including deletion), or explicitly superseded, discard any unpublished correction based on it. Evaluate any replacement as a fresh request, subject to the same scope and authority checks.
- Completion means ready for review, not merged. The workflow never merges, force-pushes or writes to `main`.

## Downstream skill and scheduled invocation boundaries

- Runner request: run/generation and lease version, pinned repo/checkout identity, spec path and exact implementation branch, `/speckit-implement`, mode (`implementation`, `ci_correction`, `review_correction`), and authorized task or correction context. No installation credentials in the runner. Select only the approved target checkout's exact command; no substitution. Run bounded sessions; a checkpoint waits for publication acknowledgement before starting another publication unit.
- Runner result: invocation evidence and status (`checkpoint`, `validated_complete`, `blocked`), targeted task IDs or check/comment reference, expected parent, proposed changes/validation outcome or blocker. Controller validates results and creates the published commits, not the runner. Missing or contradictory task/validation evidence is not completion.
- Scheduled trigger takes no user text or target parameters. It selects due persisted runs and revalidates relevant ownership, head, checks and comment authority; a tick is never a new assignment or an override. Stale/duplicate ticks or stale results must not duplicate effects.

See the [state model](../data-model.md) for validation and lifecycle details.
