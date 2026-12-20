# Feature Specification: Spec Kit Implementation

**Feature Branch**: `feature/002-speckit-implementation`

**Created**: 2026-12-07

**Status**: Draft

**Input**: Let users direct agent-testr-claude to implement a Spec Kit spec from either a GitHub issue or a repository spec, verify Plan completion, and deliver the work for review.

## Clarifications

### Session 2026-12-07

- Q: What evidence should the related GitHub issue show to verify that the spec’s `plan/` branch was merged? → A: The issue must link to a merged pull request whose source branch matches the spec’s `plan/` branch.
- Q: When the user supplies only a repository spec, what should establish which GitHub issue belongs to it? → A: Accept an explicit reference in either direction, but stop if the references point to different issues.
- Q: Whose pull request comments may authorize the agent to make a requested change? → A: Someone with repository write access or a formally assigned PR reviewer may authorize a change by explicitly directing the agent in a PR comment. (Amended 2026-12-19: this answer first included the original requester. See the session below.)

- Q: What should the agent do if required checks are still pending when the current run would otherwise end? → A: End the run without claiming completion and resume follow-up automatically using scheduled checks. Track GitHub event-based follow-up in a separate research issue.
- Q: What should the agent do if a repeat implementation request finds an existing branch or open pull request for the same spec? → A: Report the existing implementation branch or open pull request and wait for explicit user permission to resume.

### Session 2026-12-19

- Q: Should the deployment keep a list of repositories the workflow may work in? → A: No. It works in any repository of the deployment's GitHub organisation where its GitHub App is installed. A repository of another owner is refused before anything is read.
- Q: Should the deployment keep a list of people who may ask, mapping each to a GitHub account? → A: No. Any sender the conversation transport has verified may ask. The workflow does not know the requester's GitHub account, so the original requester no longer has authority to direct a correction in a PR comment; write access or a formal review assignment is required.
- Q: Should the workflow act as a GitHub App of its own? → A: No. It acts as the agent's one GitHub App, which holds the permissions the workflow needs.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Start implementation from a verified plan (Priority: P1)

As a user, I can point the agent at an issue or a spec and have it start implementation when both pieces of Plan evidence are present. If the evidence is missing or unavailable, I can investigate before deciding whether the agent should proceed.

**Why this priority**: The agent must select the right work and avoid starting against an unverified plan without the user's knowledge.

**Independent Test**: Submit equivalent issue and spec references and repeat with either or both Plan checks failing. Observe whether implementation starts and what the agent reports.

**Acceptance Scenarios**:

1. **Given** a GitHub issue that uniquely identifies a spec and links to a merged pull request whose source branch matches the spec’s `plan/` branch, and the spec directory on `main` contains `tasks.md`, **when** the user requests `sdd-implement` for that issue, **then** the agent comments on the issue that work is starting and invokes the target repository's `/specify-implement` on `<spec_type>/<spec_name>`.
2. **Given** the same Plan evidence and an explicit reference between the issue and spec in either direction, **when** the user supplies the repository spec instead of the issue, **then** the agent resolves the same issue and starts the same workflow. If explicit references identify different issues, it reports the conflict and stops.
3. **Given** either check fails or cannot be verified, **when** the user requests implementation, **then** the agent tells the requesting user or reviewer it believes the Plan phase is unfinished, explains each missing or unavailable item, asks the user to investigate and confirm, and does not start implementation.
4. **Given** the warning was delivered and the target spec and issue are known, **when** the user explicitly directs the agent to proceed despite the warning, **then** the agent invokes the target skill without claiming the Plan is verified and reports any prerequisite blocker the target skill returns.
5. **Given** an implementation branch or open implementation pull request already exists for the same spec, **when** the user repeats the implementation request, **then** the agent reports what already exists and waits for explicit user permission to resume.
6. **Given** an interrupted run with an owned branch or PR, **when** the user explicitly authorizes resume, **then** the agent reconciles it with recorded progress and continues at the next unfinished step without duplicating commits, PRs, or issue updates. If ownership or progress does not reconcile, it stops and explains the mismatch.

---

### User Story 2 - Deliver task-based work for review (Priority: P1)

As a user, I want the agent to publish progress as it completes tasks and open a pull request only when the planned implementation is available for review.

**Why this priority**: Task-based commits make the work reviewable, and the issue tells stakeholders where to find it.

**Independent Test**: Run an implementation with multiple independently committable task groups and inspect the branch, push order, pull request, and issue comments.

**Acceptance Scenarios**:

1. **Given** an implementation with multiple task groups, **when** those groups are completed, **then** the agent records them in separate commits, pushes each commit after creating it and before moving to the next commit, and opens a pull request only after all planned work is complete and pushed.
2. **Given** the implementation pull request has opened, **when** the agent reports that milestone, **then** it posts a comment on the related issue with a link to the pull request.
3. **Given** a commit cannot be pushed, **when** the delivery step is blocked, **then** the agent reports the blocker and does not open a pull request or claim completion.

---

### User Story 3 - Follow pull-request checks without unsolicited review edits (Priority: P2)

As a user, I want the agent to address CI/CD failures after opening the pull request and act on review feedback only when someone with repository write access or a formally assigned PR reviewer explicitly directs it in a pull-request comment.

**Why this priority**: Reviewers receive work that passes its checks without losing control over review-driven changes.

**Independent Test**: Supply a fixable failure, an unrelated or inaccessible failure, an informational comment, and explicit requests from authorized and unauthorized commenters.

**Acceptance Scenarios**:

1. **Given** an open implementation pull request with an in-scope required check failure that has not used its automatic attempt, **when** that failure is reported, **then** the agent makes one automatic fix attempt, pushes any resulting corrective commit and checks the updated result. If the same check still fails, the agent stops and reports it. An optional failure is reported without an automatic fix or a completion block.
2. **Given** required checks pass or no checks apply, **when** the implementation is complete, **then** the agent comments on the related issue that work is complete and links the pull request without claiming that it has merged.
3. **Given** a pull-request comment, **when** the agent sees it, **then** it makes no changes in response unless the comment explicitly directs the agent to act and its author is someone with repository write access or a formally assigned PR reviewer. Having made the original request gives no such authority. If both conditions hold, the agent may address the requested feedback within scope.
4. **Given** the agent cannot resolve a required check failure within scope or cannot observe required check results, **when** it reports the outcome, **then** it identifies the blocker on the related issue and does not claim completion.
5. **Given** required checks are still pending when the current run would otherwise end, **when** the run ends, **then** the agent does not claim completion and resumes follow-up automatically using scheduled checks. If required checks remain pending for six hours from when they first become pending on the current PR head, the agent notifies the requester, pauses scheduled follow-up without claiming completion, and waits for explicit direction to resume.

### Edge Cases

- A merge recorded for a different spec, or `tasks.md` found only on a non-`main` branch, does not satisfy the corresponding Plan check.
- If the spec, related issue, or issue type cannot be uniquely resolved, report what is missing and stop rather than guessing the target or branch name. A Plan override does not override target resolution.
- If the target implementation skill is unavailable, branch setup would overwrite unrelated work, or required access is denied, report the blocker without substituting a different workflow or claiming progress that did not occur.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `sdd-implement` MUST accept either a GitHub issue or a specific repository spec and resolve a unique target repository, spec directory, related issue, and issue type before starting implementation. For a spec-only request, it MUST accept an explicit reference from the spec to an issue or from an issue to the spec. If explicit references identify different issues, it MUST report the conflict and stop.
- **FR-002**: The agent MUST verify Plan completion only when both conditions hold: the related GitHub issue links to a merged pull request whose source branch matches the spec's `plan/` branch, and `tasks.md` exists in the spec's directory on `main`.
- **FR-003**: If either Plan check fails or is unavailable, the agent MUST tell the requesting user or reviewer that it believes the Plan phase is unfinished, identify each failed or unverified check and why, and ask the user to investigate and confirm before proceeding.
- **FR-004**: After that warning, the agent MUST proceed despite unverified evidence only if the user explicitly directs it to proceed. It MUST continue to treat the Plan as unverified, defer prior-phase enforcement to the target implementation skill, and report any blocker that skill returns.
- **FR-005**: The agent MUST invoke the target repository's `/specify-implement` on `<spec_type>/<spec_name>`, using the related GitHub issue type mapped to a lower-case, hyphenated branch segment and the spec directory basename as `<spec_name>`. The agent MUST NOT overwrite unrelated branch work to obtain the required branch name.
- **FR-006**: The agent MUST comment on the related issue when implementation begins, identifying the spec and implementation branch.
- **FR-007**: The agent MUST split the work into commits based on the spec's tasks, with each commit covering an identifiable task or cohesive task group. It MUST push each commit after creating it, before creating the next commit.
- **FR-008**: The agent MUST open a pull request only after all planned work is complete and pushed. It MUST then comment on the related issue that the pull request has opened and include its link.
- **FR-009**: After opening the pull request, the agent MUST monitor its CI/CD checks, report optional failures without automatically fixing them or gating completion on them, and make at most one automatic fix attempt per in-scope required check failure. It MUST push any resulting correction and recheck the updated status. If the same required check still fails on the corrective commit, it MUST stop automatic correction for that failure and report the blocker. The budget resets only after the check passes and later fails again. If required checks are still pending when the current run would otherwise end, the agent MUST end the run without claiming completion and resume follow-up automatically using scheduled checks. If the required checks cannot be observed or resolved, it MUST report the blocker on the issue rather than claiming completion.
- **FR-010**: The agent MUST comment on the related issue that work is complete, with a link to the pull request, once the requested work is pushed, the pull request is open, and all required checks pass or none apply. When the agent pushes an authorized PR feedback correction after reporting readiness, it MUST post an issue update that readiness is pending again. Once required checks pass or are confirmed not to apply to the new head, it MUST post a fresh ready-for-review update linking the PR. It MUST NOT merge the pull request as part of this workflow.
- **FR-011**: The agent MUST NOT act on pull-request comments unless the comment explicitly directs it to address the feedback and its author is someone with repository write access or a formally assigned PR reviewer. The original requester has no authority over the pull request on that ground alone. It MUST recheck the directive and the author's current authority immediately before publishing every review correction, even if the comment is unchanged, and MUST NOT publish if either cannot be verified. If the directive is edited, withdrawn (including deletion), or explicitly superseded, the agent MUST discard any unpublished work based on it and evaluate any replacement as a fresh request.
- **FR-012**: If target or issue-type resolution, branch setup, access, target skill availability, push, or pull-request creation prevents a required step from succeeding, the agent MUST report the blocked step and MUST NOT claim that the step or the workflow succeeded. Failure to confirm the start issue comment MUST block implementation. If the PR-opened or ready-for-review issue comment cannot be confirmed, the agent MUST notify the original requester and continue monitoring CI. Before retrying a milestone comment, the agent MUST check whether it already exists and MUST NOT post a duplicate. The agent MUST NOT claim completion until all required milestone comments are confirmed.
- **FR-013**: If a repeat implementation request finds an existing implementation branch or open implementation pull request for the same spec, the agent MUST report what already exists and MUST NOT resume work without explicit user permission. With that permission it MUST reconcile the owned branch or PR with recorded progress and continue at the next unfinished step without duplicating commits, PRs, or issue updates. It MUST stop and explain if ownership or progress does not match.

### Key Entities *(include if feature involves data)*

- **Repository spec**: The selected spec directory, its name, its planned tasks, and the presence or absence of `tasks.md` on `main`.
- **Related issue**: The work request with an issue type, evidence of the Plan merge, and a record of implementation milestones.
- **Implementation branch and commits**: The named branch and the published, task-based units of work prepared for review.
- **Implementation pull request**: The review record for the implementation branch, including its link, automated check results, and reviewer comments.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Both supported entry paths (issue and spec) resolve to the same planned work in a matched test case. Across the four combinations of the two Plan checks, only the both-pass case starts without explicit user authorization.
- **SC-002**: In 100% of unverified Plan test cases, the user sees a reason for each missing or unavailable item before being asked to decide whether to proceed.
- **SC-003**: In every successful multi-task delivery test, each planned change is traceable to a published unit of work, all units are published before review opens, and the issue records three milestones: start, review opened with a link, and completion.
- **SC-004**: In every review follow-up test, in-scope required failures receive at most one automatic fix attempt per failure, resulting corrections are rechecked, a persisting failure is reported without another attempt, and a pass followed by a later failure restores the attempt budget. Optional failures are reported without automatic correction or blocking completion, unresolved required checks prevent a completion claim, checks still pending at run end receive automatic follow-up, and zero unsolicited changes are made in response to review feedback.

## Assumptions

- Any sender the conversation transport has verified may make a request; the deployment keeps no list of people and does not know a requester's GitHub account. The agent works in any repository of the deployment's GitHub organisation where its GitHub App is installed, and in no repository of another owner; the deployment keeps no list of repositories. The agent acts on GitHub as one App, the same one it publishes documents as.
- The target repository provides the requested `/specify-implement` skill. The agent has authorized access to inspect the repository and issue, publish work, open a pull request, post comments, and see check results; missing access is a reported blocker.
- The spec name is the spec directory basename. Issue types are normalized to lower-case, hyphenated branch segments (for example, `Feature` becomes `feature`). An absent or unusable issue type is not inferred from labels or the issue title.
- Evidence may be rechecked after the user investigates; only an explicit instruction to proceed despite remaining gaps overrides verification. Silence or acknowledgment is not authorization.
- Completion means ready for review, not merged. The completion milestone follows applicable required checks; a check that is pending does not count as passed.
