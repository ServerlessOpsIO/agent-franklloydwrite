# Contract: The sdd-implement Skill and Its Tools

This replaces the [request-format contract of 004](../../004-github-issue-link-handling/contracts/slack-work-request.md) and the Plan override and exact sentences in [002's contract](../../002-speckit-implementation/contracts/sdd-implement.md).

## The skill

- Listed for the model as `agent:sdd-implement`, only where the deployment has the workflow turned on. Otherwise neither it nor its tools are offered.
- Its instructions say:
  - use it when a person asks for a GitHub issue to be implemented, in any words;
  - do not use it for a question or a discussion;
  - take the issue only from the words of the person asking, and from where a link points, not from what it shows;
  - ask when no issue or several are meant, and never guess a repository or number. When only the owner is left out, use the agent's own organization, and no other;
  - start nothing for a request with a condition: say it cannot wait for conditions, and to ask again when it is ready;
  - start nothing for a request with an instruction the workflow cannot follow: say it can only implement the whole issue as planned, and ask whether to go ahead;
  - ask when "it" could mean more than one issue they have discussed;
  - treat a conditional or unclear answer about resuming as no permission, and ask which one is meant when several questions are waiting;
  - never say that work was queued or started unless a tool said so.

## `start_implementation(owner, repo, issue_number)`

Checked in this order. The first that fails gives the answer, and nothing after it is done.

| Check | When it fails |
|---|---|
| No tool of this skill has handed over in this message | Refused, to the model |
| The values have the right form | Refused, to the model, which asks |
| The sender is verified, and so are their words | Fixed reply: cannot verify who is asking. Nothing is read. |
| The sender named this issue themselves, in this or another of their recent messages in the conversation | Refused, to the model, which asks for the issue. Nothing is read. |
| The issue opens as the GitHub App | Fixed reply, as today |
| Exactly one spec, one issue, and an issue type | Fixed reply naming what is missing or in conflict |
| No run is under way or paused, and no foreign or diverged work exists | Fixed reply, as today. A paused run is asked about. |
| The Plan is verified | Fixed reply: refused, which check failed or could not be made, and to ask again once it is merged |
| Nobody else has been asked about resuming this work | Fixed reply, as today: it is waiting for the person who was asked |
| No stopped work of its own exists | Fixed reply: what exists, and asks whether to resume |
| None left | Fixed reply: queued |

## `resume_implementation(owner, repo, issue_number)`

| Check | When it fails |
|---|---|
| No tool of this skill has handed over in this message | Refused, to the model |
| The sender is verified | Fixed reply, as above |
| A question about this issue is waiting for this sender | Fixed reply: no question is waiting, and if they already said yes, that was taken |
| The stopped work is still the workflow's own and has not diverged | Fixed reply, as today: stopped, and why |
| What exists is what they were shown | Fixed reply: what is there now, and asks again |
| The Plan is verified (stopped work only) | Fixed reply: refused, as above |
| None left | Fixed reply: queued to go on, or followed again |

The sender does not have to name the issue here: the waiting record does.

## What the model is told and what is sent

- With each message, the model is given what is waiting for that sender: repository, issue, spec, kind, and whether it was asked in this conversation.
- **To the model**: the answer goes to the model, which replies in its own words.
- **Fixed reply**: the workflow's text is the whole reply to the person.
- Once the workflow has answered, its text is sent even if the model or saving the conversation then fails.
- If the workflow itself fails unexpectedly, the person gets the agent's existing error reply. No outcome is claimed.
- Logs keep the route, tool, and outcome code. They never hold the message, the issue's text, or GitHub's errors.

## Unchanged

Slack ingress and signing, the signed wake-up, attempts and their isolation, publication, readiness, notices apart from their "ask again" wording, and corrections directed from pull-request comments.
