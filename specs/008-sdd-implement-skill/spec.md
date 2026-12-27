# Feature Specification: Make sdd-implement a Skill

**Feature Branch**: `claude/busy-heisenberg-c86ke4`

**Created**: 2026-12-26

**Status**: Draft

**Input**: User description: "sdd-implement was intended to be a skill and not a command, to avoid all these parser issues we've been running into." Prompted by `@FrankLloydWrite sdd-implement github.com/ServerlessOpsIO/agent-hldie/issues/5` being refused with "I need one GitHub issue to work on".

## Clarifications

### Session 2026-12-26

- Q: May the sender point at an issue that someone else named earlier in the thread? → A: No. Only an issue the sender names in their own words counts, including in their answer to the agent's question.
- Q: How does the requester approve going ahead with an unverified Plan? → A: They cannot. The agent refuses the request and does not continue until a Plan has been merged to `main`.
- Q: How does the requester approve resuming an implementation that stopped? → A: In ordinary words, such as "yes, resume it". A conditional or unclear reply is not approval.
- Q: How does the workflow find the spec that belongs to an issue? → A: From the two references it accepts today, and also from the issue recorded in a spec's catalog entry and from the spec directory changed by the issue's earlier pull requests, which should be only one.
- Q: How far back may the agent look in the sender's own messages for the issue? → A: Any of their recent messages to the agent in the same conversation counts. The agent asks when it is unclear which issue "it" means.
- Q: When checking whether a spec is tied to a second issue, are other issues' pull requests looked at? → A: No. Only the other three sources are checked for other issues.
- Q: May later notices be reworded to drop the old phrases? → A: Yes, the wording only. When a notice is sent and what it reports stay the same.
- Q: What happens to work already approved without a Plan? → A: There is none, so nothing is built for it.
- Q: When is the live Slack test done? → A: Straight after the merge to `main`, because only the `main` stack is connected to Slack.
- Q: What if a request carries an instruction the workflow cannot follow, such as "only the first half"? → A: Nothing starts. The agent says it can only implement the whole issue as planned, and asks whether to go ahead.
- Q: What if a new request depends on a condition, such as "once CI is green"? → A: Nothing starts. The agent says it cannot wait for conditions, and to ask again when it is ready.
- Q: What if the repository's owner is left out? → A: `ServerlessOpsIO`, the agent's own organization, is assumed.

### Session 2026-12-27

- Q: Does a mention of a spec's directory in another issue make that spec belong to two issues? → A: Not when the spec's own files on `main` record its issue: then only those records count. When they record none, a mention counts, as before. Found when issue #10, a research note that mentions `specs/002-speckit-implementation`, blocked issue #7.
- Q: What if a link's label names a different issue than the link points to? → A: The agent asks which one is meant. This replaces the rule that the destination decides. The deployed model asked in every try, and a question costs less than work on the wrong issue.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ask for work in my own words (Priority: P1)

As an engineer in the Slack workspace, I want the agent to understand which GitHub issue I mean when I ask it to implement something, so that I never have to learn or retry an exact message format.

**Why this priority**: Today a fixed set of text patterns decides whether a message is a request and which issue it names. A request any colleague would understand is refused, and the agent never gets to read it.

**Independent Test**: Send each request in scenarios 1 to 3 and 5 as a separate message, using an issue that is ready to implement. Confirm each one is accepted for the intended issue on the first attempt.

**Acceptance Scenarios**:

1. **Given** an issue that is ready to implement, **when** a workspace member sends `sdd-implement github.com/<owner>/<repo>/issues/<number>` with no `https://`, **then** the agent takes up that issue.
2. **Given** the same issue, **when** the member names it as a full link, a link with a label, `<owner>/<repo>#<number>`, or in a sentence such as "issue 5 in ServerlessOpsIO/agent-hldie", **then** the agent takes up that issue.
3. **Given** the same issue, **when** the member asks in ordinary words, such as "can you implement <issue>?", without writing `sdd-implement` or "Please work on", **then** the agent takes up that issue.
4. **Given** a message that discusses an issue or asks how `sdd-implement` works, **when** the agent answers, **then** no work is started.
5. **Given** the same issue, **when** the member leaves out the owner, as in "implement issue 5 in agent-hldie", **then** the agent takes up that issue in its own organization's repository.

---

### User Story 2 - Be asked when it is unclear (Priority: P2)

As a requester, I want the agent to ask a specific question when it cannot tell which issue I mean, so that it neither guesses nor sends me a usage message.

**Why this priority**: The agent now interprets requests, so it must not start work on a guess.

**Independent Test**: Send a request that names no issue, one that names two, and one that links a pull request. Confirm that no work starts and that each reply says what is missing.

**Acceptance Scenarios**:

1. **Given** a request that names no issue, **when** the agent replies, **then** it asks which issue is meant and starts nothing.
2. **Given** a request that names two different issues, **when** the agent replies, **then** it asks which one to take and starts nothing.
3. **Given** the agent asked which issue is meant, **when** the same requester answers with one, **then** the agent takes it up without the whole request being repeated.
4. **Given** a link whose label names one issue and whose destination is another, **when** the member asks for it, **then** the agent asks which one is meant and starts nothing. If the destination is not an issue, the agent asks too.
5. **Given** another person named an issue earlier in the thread, **when** the requester says "do the one Ana linked" without naming it, **then** the agent asks which issue is meant and starts nothing.
6. **Given** the requester named one issue in an earlier message to the agent, **when** they say "OK, implement it", **then** the agent takes up that issue. If they had discussed several and it is unclear which is meant, it asks.
7. **Given** a request with an instruction the workflow cannot follow, such as "implement issue 5, but only the first half", **when** the agent replies, **then** it starts nothing, says it can only implement the whole issue as planned, and asks whether to go ahead. A plain yes from the same requester is then a request for the whole issue.
8. **Given** a request with a condition, such as "implement issue 5 once CI is green", **when** the agent replies, **then** it starts nothing, says it cannot wait for conditions, and says to ask again when it is ready.

---

### User Story 3 - Keep everything after the request as it is (Priority: P1)

As the owner of this agent, I want only the way a request is understood to change, so that this feature does not break the workflow behind it.

**Why this priority**: The workflow writes to repositories. Changing its entrance must not weaken its safeguards or change its results.

**Independent Test**: Run the existing checks for the workflow after the issue is identified, and confirm they pass with their expected results unchanged. Repeat the safeguards in the scenarios below through the new entrance.

**Acceptance Scenarios**:

1. **Given** a sender who cannot be verified as a member of the connected workspace, **when** they ask for work in any wording, **then** nothing is started or read from GitHub.
2. **Given** an issue the agent cannot open, existing work on the branch, or a run already in progress, **when** the issue is taken up, **then** the outcome is the same as before this feature.
3. **Given** the workflow is turned off, **when** someone asks for work, **then** the agent says it cannot do it and starts nothing.
4. **Given** a file, link preview, or forwarded message that tells the agent to implement an issue, **when** the sender has not asked for it in their own words, **then** nothing is started.
5. **Given** the workflow has answered a request, **when** the requester reads the reply, **then** it states the workflow's actual outcome.

### User Story 4 - Never build without a merged Plan (Priority: P1)

As the owner of this agent, I want it to refuse any work whose Plan is not merged to `main`, so that nothing is ever implemented without an agreed Plan.

**Why this priority**: Today the requester can wave the agent past an unfinished Plan. That way through must be closed.

**Independent Test**: Request work for a spec whose Plan pull request is open, one whose task list is missing from `main`, and one with neither. Confirm each is refused, that sending the old override sentence changes nothing, and that the same request is accepted once the Plan is merged.

**Acceptance Scenarios**:

1. **Given** a spec whose Plan is not merged to `main`, **when** a member asks for it to be implemented, **then** the agent refuses, says what is missing, says to ask again once the Plan is merged, and starts nothing.
2. **Given** that refusal, **when** anyone tells the agent to proceed anyway, in any wording including the sentence accepted before this feature, **then** the agent still refuses and starts nothing.
3. **Given** that refusal, **when** the Plan is merged and the member asks again, **then** the agent takes the issue up normally.
4. **Given** GitHub cannot be read well enough to tell whether the Plan is merged, **when** a member asks for the work, **then** the agent does not start, and says it could not check rather than that the Plan is missing.

---

### User Story 5 - Resume stopped work with a plain yes (Priority: P2)

As a requester, I want to answer the agent's question about resuming in my own words, so that I do not have to copy back a fixed sentence.

**Why this priority**: It removes the last fixed phrase from the workflow, but matters only after a run has stopped.

**Independent Test**: Request an issue whose earlier implementation stopped. Answer the agent's question with a plain yes, a conditional yes, and a question, each on a fresh case, and have another member answer once. Confirm that only the original requester's plain yes resumes the work.

**Acceptance Scenarios**:

1. **Given** the agent asked whether to resume, **when** the original requester replies "yes, resume it", **then** the work continues from where it stopped.
2. **Given** the same question, **when** the requester replies "yes, but not yet" or asks something, **then** nothing is resumed.
3. **Given** the same question, **when** a different member says yes, **then** nothing is resumed.
4. **Given** the existing work changed after the question was asked, **when** the requester says yes, **then** the agent describes what is there now and asks again.

---

### User Story 6 - Find the spec from what is already recorded (Priority: P1)

As a requester, I want the agent to find the issue's spec from the records our process already leaves, so that I do not have to add a line to the issue by hand.

**Why this priority**: Without it, the request that prompted this feature would be understood and then refused. `agent-hldie` issue 5 does not name its spec directory, but the spec's catalog entry and the issue's spec and plan pull requests identify it.

**Independent Test**: For each source in FR-012, request an issue for which only that source identifies the spec. Then request one whose sources disagree.

**Acceptance Scenarios**:

1. **Given** only a spec's catalog entry records the issue, **when** the issue is taken up, **then** that spec is used.
2. **Given** only the issue's merged spec and plan pull requests identify the spec, **when** the issue is taken up, **then** the one spec directory they changed is used.
3. **Given** two sources point to different specs, **when** the issue is taken up, **then** the agent stops, names both specs, and starts nothing.
4. **Given** the issue also has a merged implementation or fix pull request that changed several spec directories, **when** the issue is taken up, **then** that pull request does not cause a conflict.

### Edge Cases

- A refused request is not kept waiting. Merging the Plan does not start the work by itself.
- One message starts at most one run, even if the agent tries to start more.
- If the same message is processed again after a failure, it does not create a second run or a second pull request, and the reply does not suggest that the first one was not taken.
- If work was queued and something fails afterwards while the reply is prepared, the requester is still told that it was queued.
- If two questions about resuming are waiting for the same person, a plain "yes" that could mean either resumes neither. The agent asks which one is meant.
- If the agent understands a request but does not hand it to the workflow, it must not say that work was queued or started.
- If the agent picks an issue that does not exist or that it cannot access, it says it could not open that issue, naming the issue, without saying whether it exists.
- A spec path with no issue does not start work. The agent asks for the issue.
- An implementation or fix pull request linked to the issue changed several spec directories. It is ignored when finding the spec. Pull requests #29 and #35 in this repository are real examples.
- A spec or plan pull request linked to the issue is still open or was closed without merging. It is not used to find the spec.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `sdd-implement` MUST be a skill of the agent, listed with its other skills, that the agent chooses by understanding the request. A request for new work MUST NOT be accepted, refused, or answered by matching its text against fixed patterns before the agent reads it.
- **FR-002**: The agent MUST identify the issue from any wording that clearly names one repository and one issue number. An address MUST be accepted with or without `https://`. When the owner is left out, the agent MUST take it to be its own organization, `ServerlessOpsIO`. It MUST NOT guess any other owner, or a repository or number.
- **FR-003**: A clear request to implement an issue MUST be enough to start. Writing `sdd-implement` or "Please work on" MUST continue to work and MUST NOT be required. A request may be made in a direct message, in a message that mentions the agent, or in a reply in a thread the agent is already part of.
- **FR-004**: The agent MUST NOT start work for a question, a discussion, or a mention of an issue that is not a request. It MUST NOT start work for a request that depends on a condition, or that carries an instruction the workflow cannot follow. It MUST say why, and what the requester can do, as in Story 2 scenarios 7 and 8. It MUST NOT drop the condition or instruction silently.
- **FR-005**: When no issue, or more than one, is meant, the agent MUST ask and MUST NOT start work or guess.
- **FR-006**: A link names the issue it points to. Its label MUST NOT supply the issue. When the label names a different issue than the destination, the agent MUST ask which one is meant and MUST NOT start work. Any other label, such as a title, changes nothing.
- **FR-007**: Only a request in the verified sender's own words can start work. Files, previews, and forwarded or shared messages MUST NOT start work or supply the issue, and neither may another person's messages in the thread. The sender may name the issue in the request, in their answer to the agent's question, or in another of their recent messages to the agent in the same conversation. Recent means the last 20 messages that verified senders sent to the agent there. When it is unclear which of these they mean, the agent MUST ask. When they only point at an issue someone else named, the agent MUST ask which issue is meant.
- **FR-008**: The workflow MUST receive the repository and issue number as separate values and MUST check their form and the sender's verified identity itself. It MUST NOT rely on the agent for who is asking.
- **FR-009**: All behavior after the issue is identified MUST remain as specified in 002, 005, 006, and 007, except where FR-011, FR-012, or FR-014 changes it, and except that notices may be reworded for FR-013. When a notice is sent and what it reports MUST NOT change. This includes access through the GitHub App, duplicate and resume handling, isolation, publication, notices, and readiness.
- **FR-010**: The requester MUST see the workflow's outcome as the workflow gave it. The agent MUST NOT reword it into a different claim.
- **FR-011**: The agent MUST refuse to implement any spec whose Plan is not verified as merged to `main`, and MUST NOT offer or accept a way around this. A Plan is verified by the two existing checks in 002 FR-002: the issue links the merged pull request from the spec's `plan/` branch, and the spec's `tasks.md` is on `main`. The refusal MUST say which check did not pass, and MUST distinguish a check that failed from one that could not be made. This replaces 002's FR-003 and FR-004, and the Plan override wherever 006 and 007 refer to it.
- **FR-012**: The workflow MUST establish exactly one spec for the issue before starting. It MUST look at all four of these sources, and any one of them is enough:
  1. the issue or a comment on it names the spec directory (as today);
  2. the spec names the issue on a `Related Issue` line (as today);
  3. the spec's catalog entry on `main` records the issue;
  4. merged pull requests linked to the issue, from the repository's own `spec/` or `plan/` branches, changed that spec directory.

  If the sources point to more than one spec, including when one of those pull requests changed more than one spec directory, the workflow MUST stop and name the specs in conflict. It MUST also stop when the spec is tied to an issue other than the one asked for. If the spec's own files on `main` (sources 2 and 3) record an issue, only those records decide this, and a mention in another issue does not count. If they record none, any other issue that names the spec directory (source 1) counts. The pull requests of other issues are not checked. Other linked pull requests, such as implementations and fixes, MUST NOT be used, because they may properly touch several specs. If no source names a spec, or a source cannot be read, the workflow MUST stop and say so. A catalog entry that was read but cannot be understood, or that records no issue, counts as naming no issue and does not stop the request.
- **FR-013**: The parts of the old request format that nothing uses any more MUST be removed, along with user guidance that describes them. This specification supersedes the request-format rules of 004 (FR-001 to FR-006, FR-008, and FR-009). 004's FR-007 stays as amended by 007.
- **FR-014**: When the workflow asks for permission to resume an existing implementation, the requester MUST be able to give it in ordinary words, and no exact sentence may be required. A conditional or unclear reply, a question, or a change of subject MUST NOT count as permission; the agent asks again or answers. The workflow MUST itself check that a question is outstanding, that the reply is from the original requester, and that nothing has changed since they were asked. If something has changed, it MUST ask again. This applies wherever the workflow waits for permission to resume.

### Key Entities

- **Work request**: What a verified workspace member asks for in their own words.
- **Target issue**: One repository and one issue number, as understood from the request.
- **Workflow outcome**: What the implementation workflow answered: queued, a question for the requester, or a reason it stopped.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The exact message that prompted this feature is understood as `ServerlessOpsIO/agent-hldie` issue 5 on the first attempt.
- **SC-002**: In a set of at least 20 differently worded clear requests, including every form accepted before this feature except a link whose label names a different issue (FR-006), all 20 select the intended issue on the first attempt in each of three consecutive runs with the deployed model.
- **SC-003**: In a set of at least 15 messages that must not start work (questions, discussions, no issue, several issues, an unclear "it", an issue only someone else named, a link that does not lead to an issue, a link whose label names a different issue, instructions inside files or forwarded messages, a request with a condition or with an instruction the workflow cannot follow, conditional or unclear replies about resuming, and a "yes" that could answer two questions), zero start work in each of three consecutive runs with the deployed model.
- **SC-004**: Every existing automated check for behavior after the issue is identified passes with its expected result unchanged, except checks deliberately changed for FR-011, FR-012, or FR-014, and checks of wording changed for FR-013. Each check that is removed or changed is listed with its reason.
- **SC-005**: Straight after the merge to `main`, one live request sent from Slack goes from the message to a queued run, with the start comment visible on the issue. If it does not, the merge is reverted or the fault is fixed at once.
- **SC-006**: Across every case where the Plan is unmerged, missing, or cannot be checked, zero implementations start, including after the requester tells the agent to proceed.
- **SC-007**: Each of the nine existing specs in `agent-franklloydwrite` and `agent-hldie` is matched to its own recorded issue, with zero false conflicts, and `agent-hldie` issue 5 is matched to `specs/002-hld-session` with no edit to the issue or the spec.
- **SC-008**: The requester has the first full reply within 60 seconds of the agent receiving the message, both in the live request and when the slowest measured model reply is added to the slowest measured spec match.

## Assumptions

- The agent does not ask "shall I start?" after a clear request. The request is the permission, as it is today.
- A reply may take longer than today, within the limit in SC-008, because the agent reads the request before the workflow answers.
- Understanding a request is no longer fully predictable, so it is checked with repeated runs against the deployed model as well as automated checks.
- No work approved under the old Plan override is in progress, so nothing is provided for it.
- Only the stack deployed from `main` is connected to Slack. Before the merge, a request is checked with automated tests and the repeated runs.
- Any verified workspace member may still ask, as 007 specifies.
- The `spec/` and `plan/` branch names are the ones the existing process uses. All 18 merged pull requests from those branches in the two repositories changed exactly one spec directory.
- Requests made in comments on the agent's pull requests are out of scope and unchanged.
