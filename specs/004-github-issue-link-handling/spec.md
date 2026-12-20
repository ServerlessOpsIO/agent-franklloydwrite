# Feature Specification: GitHub Issue Link Handling

**Feature Branch**: `bug/004-github-issue-link-handling`

**Created**: 2026-12-19

**Status**: Draft

**Input**: Fix how FrankLloydWrite identifies GitHub issues in Slack work requests, and remove direct repository-spec input as a way to assign work.

## Clarifications

### Session 2026-12-19

- Q: If a Slack work request names two different GitHub issues but only one can be opened, should the agent ask the user to choose or proceed with the accessible issue? → A: Ask the user to choose whenever the message contains supported references to distinct GitHub issues, before checking whether either issue can be opened.

- Q: What should the agent tell the Slack user when the only GitHub issue they supplied cannot be opened? → A: Do not start work. Suggest retrying if GitHub explicitly reports a temporary failure; otherwise, say the supplied issue could not be opened without claiming whether it exists.

- Q: Should GitHub issue links with a trailing slash, query parameters, or a fragment such as a comment link count as references to the underlying issue? → A: Accept one trailing slash and ignore query parameters and fragments when the GitHub host and issue path otherwise match.

- Q: Where in a Slack work request should the agent look for issue references? → A: Count only references and link destinations in the user-authored message body; ignore previews, attachments, and forwarded or shared messages.

### Session 2026-12-19 (amendment)

- Q: Which repositories may an issue be in, now that the deployment keeps no list of approved repositories? → A: Any repository of the deployment's GitHub organisation. One where the agent's GitHub App is not installed is answered as an issue that could not be opened. A repository of any other owner gets the repository refusal, with nothing read.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Assign work from Slack using a GitHub issue (Priority: P1)

As a Slack user, I want FrankLloydWrite to find the issue I give it, whether I paste a URL, label a link, or type a short GitHub reference, so I can assign work without reformatting my message.

**Why this priority**: The agent needs to find the right issue before it can start work. Slack formatting should neither block the request nor send the agent to the wrong issue.

**Independent Test**: Send a separate Slack message beginning with “Please work on” for each example below. Use accessible test issues in place of the sample owner, repository, and issue numbers. For each request, verify that the agent uses the specified issue as the source of work. For cases with conflicting display text, verify that it does not select the issue named in the label.

**Acceptance Scenarios**:

| Case | What the user supplies after “Please work on” | Expected result |
| --- | --- | --- |
| 1. Slack link | A Slack link labeled `Fix the typo` pointing to `https://github.com/example/project/issues/42` (shown in Slack link notation as `<https://github.com/example/project/issues/42\|Fix the typo>`). | The agent uses `example/project#42`. |
| 2. URL with an embedded link | Displayed URL `https://github.com/example/project/issues/99` linked to `https://github.com/example/project/issues/42`. | The agent uses `example/project#42`, not issue 99. |
| 3. URL without an embedded link | Plain `https://github.com/example/project/issues/42`, including when Slack delivers it as `&lt;https://github.com/example/project/issues/42&gt;`. Repeat with literal `<` and `>` around the URL. | The agent uses `example/project#42` in all variants. |
| 4. GitHub reference with an embedded link | Displayed reference `example/project#99` linked to `https://github.com/example/project/issues/42`. | The agent uses `example/project#42`, not issue 99. |
| 5. Plain GitHub reference | `example/project#42` without a link. | The agent uses `example/project#42`. |

### Edge Cases

- If a link label looks like a valid issue but its embedded destination is not a GitHub issue, the agent does not fall back to the label. For example, a label of `example/project#42` linking to `https://github.com/example/project/pull/42` is not a valid issue input.
- If the message contains only a direct reference to a repository spec, such as `specs/004-github-issue-link-handling/spec.md`, or no supported issue input, the agent does not start work and asks for a GitHub issue link or reference.
- If a message contains a repository spec reference alongside one valid issue input, only the issue determines the work to start. If the message contains supported references to more than one distinct GitHub issue, the agent asks the user to specify one before checking whether any of the issues can be opened and does not start work until the target is clear.

- Issue URLs with an otherwise matching GitHub host and issue path identify the same underlying issue whether or not they include one trailing slash, query parameters, or fragments such as comment anchors. These variants do not trigger the multiple-issue prompt when they all refer to the same issue.
- If the only supplied GitHub issue is in a repository outside the deployment's GitHub organisation, the agent gives the repository refusal without reading GitHub or starting work. If the repository is in the organisation but the issue cannot be opened, including because the agent's GitHub App is not installed there, the agent does not start work. If GitHub explicitly reports a temporary failure, the agent suggests retrying. Otherwise, it says the supplied issue could not be opened without claiming whether it exists.

- If a supported issue reference appears only in a preview, attachment, or forwarded or shared message, it does not count as a work target or trigger a prompt to choose between issues.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: FrankLloydWrite MUST accept all five issue input patterns in the acceptance scenarios within a Slack work request.
- **FR-002**: When an issue input has an embedded link, the agent MUST use the link destination rather than the displayed text, even if the displayed text names a different issue. A destination that is not a GitHub issue MUST NOT be replaced by an issue inferred from the label.
- **FR-003**: For a URL without an embedded link, the agent MUST recognize the GitHub issue with or without surrounding Slack angle brackets, whether received as literal `<` and `>` or as `&lt;` and `&gt;`.
- **FR-004**: For an unlinked `owner/repo#number` reference, the agent MUST use the owner, repository, and issue number in that reference to identify the GitHub issue. Count `example/project#42`, `example/project#42.`, `example/project#42. extra`, and `example/project#42.extra` as references to issue 42; do not count `example/project#42extra`.
- **FR-005**: The agent MUST NOT accept a direct repository spec reference as a work target or let it override an issue. With no valid issue input, the agent MUST ask the user for a GitHub issue link or reference without starting work.
- **FR-006**: If a request contains supported references to more than one distinct GitHub issue, the agent MUST ask the user to specify one before checking whether any of the issues can be opened, without starting work.

- **FR-007**: If the only supplied GitHub issue is in a repository of the deployment's GitHub organisation but cannot be opened, including because the agent's GitHub App is not installed there, the agent MUST NOT start work. It MUST suggest retrying when GitHub explicitly reports a temporary failure; otherwise, it MUST report that the supplied issue could not be opened without stating whether it exists. For a repository of any other owner, the agent MUST instead give the repository refusal without reading GitHub or starting work.

- **FR-008**: When the GitHub host and issue path otherwise match, the agent MUST accept one trailing slash and ignore query parameters and fragments when identifying the issue.

- **FR-009**: The agent MUST consider only issue references and link destinations in the user-authored Slack message body. It MUST ignore previews, attachments, and forwarded or shared messages when identifying work targets.

### Key Entities *(include if feature involves data)*

- **Slack work request**: A message asking the agent to perform work, whether or not it contains a supported GitHub issue reference. A supported issue reference is required to assign work, not to recognize the request. An issue link can have separate display text and a link destination.
- **GitHub issue**: The source of work, identified by its repository owner, repository name, and issue number. A pull request, repository page, or spec file is not an issue work target.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In five separate Slack work requests, one per supported pattern, the agent uses the intended GitHub issue on the first request in all five cases with no reformatting or resubmission by the user. Repeat case 3 for each listed wrapping variant; all variants must select the same issue.
- **SC-002**: Neither conflicting-label example selects the issue shown in the label, and the example with a pull request as the link destination does not start work or fall back to the label.
- **SC-003**: In the spec-only, missing-issue, and multiple-issue cases, zero work starts occur and the user receives guidance on what issue input to provide. In the multiple-issue case, the agent asks the user to choose before attempting to open any issue, including when only one would be accessible. In the mixed spec-and-issue case, only the issue is used as the work target.

- **SC-004**: When the only supplied issue is in a repository of the deployment's GitHub organisation but cannot be opened, verify that zero work starts occur in both cases: an explicit temporary GitHub failure prompts a retry suggestion, and a failure not explicitly reported as temporary produces a message that the issue could not be opened without claiming whether it exists. For a repository of any other owner, verify the separate refusal with zero GitHub reads and zero work starts.

- **SC-005**: Verify that links to the same accessible issue with one trailing slash, query parameters, or a comment fragment each select the underlying issue. When supplied together in one request, they select that same issue without prompting the user to choose.

- **SC-006**: For each ignored content type (preview, attachment, forwarded message, and shared message), verify that an issue reference found only there does not start work. If the user-authored body names a different accessible issue, verify that the agent selects the issue from the body without prompting the user to choose.

## Assumptions

- Any Slack sender the agent answers may assign work; the deployment keeps no list of people or of repositories. The agent's GitHub App being installed on a repository of the organisation is what lets it work there.
- A successful Slack request includes at least one supported GitHub issue input. For the five positive acceptance scenarios, the selected issue exists and is accessible to the agent under its existing permissions.
- The request is intended to assign one issue at a time. When multiple distinct issues are supplied, asking the user to pick one is safer than guessing.
- Success is identifying the correct issue for work, not completing the work described in that issue.
