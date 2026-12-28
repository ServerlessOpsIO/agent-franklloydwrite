# Feature Specification: Conventional Commit Messages

**Feature Branch**: `feature/009-conventional-commit-messages`

**Created**: 2026-12-28

**Status**: Draft

**Input**: User description: "As an agent I use conventional commits." agent-franklloydwrite's commit messages have a first line such as "Implement T004 of specs/002-hld-session", followed by "Tasks: T004", "Spec: specs/002-hld-session" and "Refs #5". The first line is not a conventional commit. The first line is to become a conventional commit whose type and description come from the commit's content, the lines after it are kept, an optional longer message may be added between them, and the pull request is named `<spec_type>: <short_description>` from the spec's `catalog-info.yaml`.

## Clarifications

### Session 2026-12-28

- Q: How should it be decided that a commit which corrects a failing check, or applies a review comment, relates to a task and so carries a `Tasks:` line? → A: The agent that makes the change names the task ids. They are accepted only if every one is a task id of the spec's `tasks.md` that was already published in an earlier commit. An invalid id is treated like an invalid first line.
- Q: When the agent fails twice to give a valid first line, what exactly stops for each kind of commit? → A: Each form uses its existing failure path. A task or follow-up commit stops the implementation as blocked, to be resumed by asking again. A check correction counts as the one automatic correction having failed, so the check is reported unresolved and the pull request is not ready. A review-comment change fails that one request with nothing changed, and the pull request is still followed.
- Q: What should be checked automatically about the agent's own words in the first line and the longer message, beyond the format rules, before a commit is published? → A: Nothing more. FR-007 is an instruction to the agent and is judged by a reviewer's sample only.
- Q: In the pull request description's table of commits, what should the "For" column show for a correction or review-comment commit that now also relates to tasks? → A: The check or the review comment, exactly as before this feature. The tasks appear only in the commit message.
- Q: Is a first line valid when it gives a real description and also mentions a task id, such as `feat: add the session record store (T004)`? → A: Invalid. Any task id (T followed by digits) in the first line fails the check and the line is asked for again. Task ids belong only on the `Tasks:` line.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Read what a commit does from its first line (Priority: P1)

As someone reading the history of a branch the agent wrote, I want each commit's first line to be a conventional commit that says what the commit changes, so that I can tell a feature from a fix or a test at a glance and the history works with tools that read conventional commits.

**Why this priority**: This is the problem reported. Today every first line is fixed wording about task numbers, such as "Implement T004 of specs/002-hld-session". It says nothing about the change and is not a conventional commit.

**Independent Test**: Have the agent implement a spec whose tasks include new behavior, a correction, and tests. Read the first line of every commit it publishes and confirm that each one is a conventional commit whose type and description fit what that commit changed.

**Acceptance Scenarios**:

1. **Given** the agent publishes a commit that implements one or more tasks, **when** the commit is read, **then** its first line has the form `<type>: <description>` or `<type>(<scope>): <description>`, for example `feat: add the session record store`, and not "Implement T004 of specs/002-hld-session".
2. **Given** a commit that follows up tasks already published, **when** it is read, **then** its first line is a conventional commit in the same form, and not "Follow up T004 of …".
3. **Given** a commit that corrects the work for a failing required check, **when** it is read, **then** its first line is a conventional commit that describes the correction, and not "Correct … for the check …".
4. **Given** a commit that applies a review comment, **when** it is read, **then** its first line is a conventional commit that describes what was changed for the comment, and not "Apply review comment … to …".
5. **Given** a spec whose type is `bug`, **when** one of its commits adds new behavior that the fix needs, **then** that commit's type is `feat`. The spec's type does not decide the commit's type.
6. **Given** two commits of the same spec that change different things, **when** they are read, **then** their descriptions differ and each describes its own change.

---

### User Story 2 - Keep the lines that tie a commit to its work (Priority: P1)

As the owner of this agent, I want every line after the first to stay as it is today, so that each commit can still be traced to its tasks, its spec, and its issue.

**Why this priority**: The lines after the first are the record of what a commit is for. Changing the first line must not lose or reorder them.

**Independent Test**: Publish one commit of each of the four forms and compare everything after the first line with what the same commit would have carried before this feature.

**Acceptance Scenarios**:

1. **Given** a commit that implements or follows up tasks, **when** it is read, **then** its last three lines are `Tasks: <task ids>`, `Spec: <spec directory>`, and `Refs #<issue number>`, in that order.
2. **Given** a commit that corrects for a check, **when** it is read, **then** its last two lines are `Spec: <spec directory>` and `Refs #<issue number>`, with the line `Check: <check name>` before them, as today. When the correction relates to a task, a `Tasks: <task ids>` line comes between the `Check:` line and the `Spec:` line. When it relates to no task, there is no `Tasks:` line.
3. **Given** a commit that applies a review comment, **when** it is read, **then** its last two lines are `Spec: <spec directory>` and `Refs #<issue number>`, with the line `Review-Comment: <comment>` before them, as today. When the change relates to a task, a `Tasks: <task ids>` line comes between the `Review-Comment:` line and the `Spec:` line. When it relates to no task, there is no `Tasks:` line.
4. **Given** any commit the agent publishes for a spec, **when** it is read, **then** a blank line separates the first line from what follows.

---

### User Story 3 - Recognize a pull request by its spec (Priority: P2)

As a reviewer, I want the agent's pull request to be named after the spec's type and title, so that I can tell from a list of pull requests what each one delivers.

**Why this priority**: Today the name is "Implement specs/008-sdd-implement-skill (#37)", which shows a directory and not what the work is. It is worth less than the commit messages because there is one pull request for many commits.

**Independent Test**: Have the agent open a pull request for a spec whose catalog entry has the type `feature` and the title "008 - Make sdd-implement a skill", for issue #37. Confirm that the pull request is named `feature: Make sdd-implement a skill (#37)`.

**Acceptance Scenarios**:

1. **Given** a spec whose catalog entry has the type `feature` and the title "008 - Make sdd-implement a skill", **when** the agent opens its pull request for issue #37, **then** the pull request is named `feature: Make sdd-implement a skill (#37)`.
2. **Given** a spec whose catalog entry has the type `bug`, **when** the agent opens its pull request, **then** the name begins with `bug: `. The type is used as it is written and is not turned into a conventional commit type.
3. **Given** the agent opens a pull request, **when** its description is read, **then** the description is the same as before this feature, including its `Refs #<issue number>` line.

---

### User Story 4 - Learn why a change was made (Priority: P3)

As someone reading a commit, I want the agent to be able to add a longer explanation when the first line is not enough, so that I can learn what the code does or why it was changed without opening the diff.

**Why this priority**: It adds to the first line and is optional. The first two stories stand without it.

**Independent Test**: Have the agent publish one commit with a longer message and one without. Confirm that the longer message sits between the first line and the kept lines, and that the commit without one has only the first line, a blank line, and the kept lines.

**Acceptance Scenarios**:

1. **Given** the agent adds a longer message, **when** the commit is read, **then** the message comes after the first line and before the kept lines, with a blank line on each side.
2. **Given** the agent adds no longer message, **when** the commit is read, **then** the commit has the first line, one blank line, and the kept lines, and nothing else.
3. **Given** a longer message, **when** it is read, **then** it explains what the code does or why the change was made, and the kept lines are still the last lines of the commit.

### Edge Cases

- The agent gives no first line, or one that is not a conventional commit: an unknown type, no colon and space, an empty description, or more than one line. The commit is never published with that line. The agent is asked again for a first line. If that fails again, the work stops in the way that form of commit already stops: the implementation is blocked, the one automatic correction has failed, or the one review request has failed (FR-009).
- The agent gives a description that only repeats the old wording, such as "implement T004 of specs/002-hld-session". That is treated as an invalid first line.
- The first line is longer than 72 characters. It is treated as an invalid first line and is not cut short in the middle of a word.
- One commit carries more than one kind of change, such as a feature with its tests. The type is that of the main change, and the commit is still one commit.
- A commit covers many tasks. The first line describes the change and contains no task id. A first line such as `feat: add the session record store (T004)` is invalid and is asked for again (FR-005, FR-009). All of them are on the `Tasks:` line, as today.
- A longer message contains a line that looks like one of the kept lines, such as a line starting with `Tasks:` or `Refs #`. The longer message is left out, so that the kept lines are never doubtful.
- The first line or the longer message would repeat text that a person wrote in a review comment or that a check printed. It is in the agent's own words about the change. The comment and the check stay identified on their kept lines only.
- The spec's catalog entry cannot be read, has no type, or has no title. The work stops and the problem is reported. It has to be resolved first. No pull request is opened under another name (FR-014).
- A correction or a review-comment commit names a task id that is not in the spec's `tasks.md`, or one that no earlier commit published. The id is not accepted. The agent is asked again, and the work stops if it fails again (FR-010).
- The spec's title has no number in front. The whole title is used as the short description.
- The spec's title contains a second " - " after the number, such as "010 - Slack - retry". Only the number and the first separator are removed.
- Work that began before this feature is resumed. Its commits already published keep their messages, and new commits use the new form. A pull request that is already open keeps its name.

## Requirements *(mandatory)*

### Functional Requirements

**The first line of a commit**

- **FR-001**: The first line of every commit the agent publishes while implementing a spec MUST be a conventional commit: `<type>: <description>`, optionally with a scope as `<type>(<scope>): <description>`, and optionally with `!` before the colon for a breaking change.
- **FR-002**: FR-001 MUST apply to all four forms of commit: one that implements tasks, one that follows up tasks, one that corrects for a required check, and one that applies a review comment.
- **FR-003**: The type MUST be one of `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, and `revert`.
- **FR-004**: The type MUST be chosen from what the commit changes. The spec's type, and which of the four forms the commit is, MUST NOT decide it.
- **FR-005**: The description MUST say what the commit changes. It MUST NOT be the fixed wording used before this feature ("Implement … of …", "Follow up … of …", "Correct … for the check …", "Apply review comment … to …"), and it MUST NOT contain a task id (a `T` followed by digits) anywhere in the first line, also when the rest of the description says what the commit changes. Task ids belong only on the `Tasks:` line.
- **FR-006**: The first line MUST be a single line of at most 72 characters.
- **FR-007**: The agent that makes the change MUST write the first line, because only it knows what the commit contains. It MUST write it in its own words about the change, and MUST NOT copy text from a review comment, an issue, or a check's output into it. This requirement is an instruction to the agent. Nothing checks it automatically before a commit is published: it is judged by a reviewer reading a sample. The automatic check of FR-008 covers the format rules only.
- **FR-008**: Before a commit is published, its first line MUST be checked against FR-001, FR-003, FR-005, and FR-006.
- **FR-009**: When the first line is missing or fails that check, the commit MUST NOT be published with it, and the agent MUST be asked again for a first line. When the first line is missing or fails the check again, the work MUST stop in the way each form of commit already stops, and no new stopped state is added:
  - A commit that implements or follows up tasks MUST stop the implementation as blocked. It is resumed by asking for the issue again.
  - A correction for a required check MUST count as the one automatic correction having failed. The check is reported unresolved and the pull request is not ready for review.
  - A change for a review comment MUST fail that one request with nothing changed. The pull request is still followed.

  No fixed first line is put in its place.

**The lines after the first**

- **FR-010**: Every line that followed the first line before this feature MUST be kept, with the same wording and in the same order. For a commit that implements or follows up tasks these are `Tasks: <task ids>`, `Spec: <spec directory>`, and `Refs #<issue number>`. A correction keeps its `Check: <check name>` line, and a review comment keeps its `Review-Comment: <comment>` line. When a correction or a review-comment commit relates to a task, it MUST also carry a `Tasks: <task ids>` line, placed after the `Check:` or `Review-Comment:` line and before the `Spec:` line. This line is new: before this feature those two forms had none. The agent that makes the change MUST name the task ids the commit relates to, or name none. The ids MUST be accepted only when every one is a task id of the spec's `tasks.md` that was already published in an earlier commit. When an id fails that check, the agent MUST be asked again, and the work MUST stop when it fails again, as FR-009 says of the first line.
- **FR-011**: The last two lines of every such commit MUST be `Spec: <spec directory>` and `Refs #<issue number>`. When the commit relates to a task, whichever of the four forms it is, the line before them MUST be `Tasks: <task ids>` and MUST list every task the commit relates to.
- **FR-012**: The agent MAY add a longer message that explains what the code does or why the change was made. When it does, the message MUST be placed between the first line and the kept lines, separated from each by one blank line. When it does not, exactly one blank line MUST separate the first line from the kept lines.
- **FR-013**: A longer message MUST NOT contain a line that begins as one of the kept lines does (`Tasks:`, `Check:`, `Review-Comment:`, `Spec:`, or `Refs #`). A longer message that does MUST be left out, and the commit published without it. FR-007's rule about the agent's own words applies to the longer message too.

**The pull request's name**

- **FR-014**: The pull request the agent opens for a spec MUST be named `<spec_type>: <short_description> (#<issue number>)`. The issue number stays on the end of the name, as it was before this feature. When the spec's type or title cannot be read from its catalog entry, the work MUST stop and the problem MUST be reported, because it has to be resolved first. The pull request MUST NOT be opened under the name used before this feature.
- **FR-015**: `<spec_type>` MUST be the value of the annotation `serverlessops.io/spec-type` in the spec's `catalog-info.yaml`, as it is written there. It MUST NOT be changed into a conventional commit type.
- **FR-016**: `<short_description>` MUST be `metadata.title` from the same file with its number removed: the leading number and the " - " that follows it are taken away, and the rest is used as written. This MUST give the same result as agent-sidd gives when it reads the title. A title with no leading number is used whole.
- **FR-017**: The pull request's description MUST NOT change. In its table of commits, the row for a correction or a review-comment commit MUST show the check or the review comment, as before this feature, also when the commit relates to tasks. Those tasks appear only on the commit's `Tasks:` line.

**What stays as it is**

- **FR-018**: Nothing else about publishing MUST change: which changes go into which commit, how many commits there are, when they are pushed, the branch, the notices, and the issue comments all stay as specified in 002, 006, 007, and 008.
- **FR-019**: Commits already published and pull requests already open MUST NOT be rewritten or renamed.

### Key Entities

- **Commit message**: What the agent records with one published commit. It has a first line, an optional longer message, and kept lines.
- **First line**: A conventional commit, made of a type, an optional scope, and a description of the commit's content.
- **Kept lines**: The lines that tie a commit to its work: `Tasks:`, `Check:`, or `Review-Comment:`, then `Spec:`, then `Refs #`.
- **Spec catalog entry**: The spec's `catalog-info.yaml`. It carries the spec's type and its title in the form "<number> - <title>".
- **Pull request name**: The title of the pull request the agent opens for a spec.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of the commits the agent publishes for a spec after this feature have a first line that is a conventional commit with one of the eleven types in FR-003, checked for at least one commit of each of the four forms.
- **SC-002**: Zero commits published after this feature have a first line that starts with "Implement", "Follow up", "Correct", or "Apply review comment" in the old wording.
- **SC-003**: 100% of those commits end with `Spec: <spec directory>` and `Refs #<issue number>`, and 100% of the commits that relate to a task, corrections and review-comment commits included, have `Tasks: <task ids>` as the line before them.
- **SC-004**: For one commit of each of the four forms, everything after the first line and the optional longer message is identical, character for character, to what the commit carried before this feature, except for the `Tasks:` line that a correction or a review-comment commit now carries when it relates to a task.
- **SC-005**: In the first full implementation the agent publishes after this feature, a reviewer who reads each commit's changes agrees with its type for at least 90% of the commits.
- **SC-006**: For each of the eight specs already in this repository, the pull request name worked out from its catalog entry and its issue is `<spec_type>: <title without number> (#<issue number>)`. For 008 it is `feature: Make sdd-implement a skill (#37)`, and for 004 it begins with `bug: `.
- **SC-007**: The short description in the pull request name is the same as the title agent-sidd reads from the same catalog entry, for all eight of those specs.
- **SC-008**: Every existing automated check of publishing passes with its expected result unchanged, except checks of the wording of the first line and of the pull request's name. Each check that is changed is listed with its reason.

## Assumptions

- "Conventional commit" means the Conventional Commits 1.0.0 form. The eleven types in FR-003 are the widely used set. A scope and the `!` mark are allowed and not required. A `BREAKING CHANGE:` footer is not used, because the last lines of the message are fixed.
- "Conventional commits does not apply to the PR title" means the pull request's name is not required to be a conventional commit. It uses the spec's type, such as `feature` or `bug`, and not a commit type such as `feat` or `fix`. "PR name" and "PR title" are the same thing.
- "The lines after the first line are all kept" includes the `Check:` and `Review-Comment:` lines of the correction and review-comment commits, as well as the `Tasks:`, `Spec:`, and `Refs #` lines named in the acceptance criteria. The user decided after the first draft that those two forms also carry a `Tasks:` line when the commit relates to a task. The agent that makes the change names the tasks, and they are checked against the tasks already published (FR-010).
- The 72-character limit on the first line is the common convention. The description did not give one.
- A first line that is missing or invalid is asked for again, and the work stops if it fails again (FR-009). A catalog entry whose type or title cannot be read stops the work and is reported, because it has to be resolved first (FR-014). Both were decided by the user after the first draft.
- The issue number stays on the end of the pull request's name, as `(#<issue number>)`. The user decided this after the first draft. The pull request also still refers to the issue in its description.
- The spec's catalog entry is read from `main`, where the spec's other records are read, and not from the implementation branch. The user decided this after the first draft.
- Every spec the agent implements has a catalog entry with the type annotation and a numbered title, as the description states. FR-014 covers a spec where that is not so.
- agent-sidd removes the leading number and the " - " after it, and nothing else, as read in its `src/common/common/workspace/catalog.py`. FR-016 follows that.
- Only the commits and the pull request of a spec's implementation are in scope. The commit and pull request the agent makes when it publishes a session's document, such as a high-level design, are unchanged.
- Whether a type fits a commit's content is a judgement. It is checked by a reviewer reading a sample (SC-005), and not by an automated check.
- Until now every word of a commit message was fixed wording or an identifier from GitHub. After this feature the first line and the longer message are the agent's own words. FR-007 and FR-013 keep other people's text out of them. FR-007 is not checked automatically. An @mention, an issue reference, a link, or an issue-closing keyword in the agent's words is not rejected before publishing.
