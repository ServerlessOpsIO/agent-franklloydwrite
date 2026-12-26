# Data Model: Make sdd-implement a Skill

No table, index, or migration is added. Records from before this feature stay readable; fields that are gone are ignored.

## Target issue (tool argument, not stored by itself)

| Field | Rule |
|---|---|
| `owner` | GitHub's existing owner form, at most 39 characters |
| `repo` | GitHub's existing repository form, not `.` or `..` |
| `issue_number` | Whole number from 1 to 9,999,999,999 |

## Sender's own words (agent state in AgentCore Memory)

| Field | Meaning |
|---|---|
| `principal` | The verified sender |
| `said` | Their signed message, as they wrote it |

- Added for each verified message while the workflow is on, and saved with the rest of the conversation's state.
- The latest 20 are kept for a conversation. They expire with it.
- The conversation already holds the same text, so nothing new about a person is stored. It is never logged.

## Waiting record (new, in the existing table)

| Field | Meaning |
|---|---|
| `pk` | `waiting#<principal>` |
| `sk` | The run's existing key |
| `repository`, `issue_number`, `spec_dir` | What the question is about |
| `kind` | `stopped_work` or `pending_checks` |
| `reply_context` | Where it was asked |

- Written when a run starts waiting for its requester, and removed when it stops waiting.
- It is a pointer and proves nothing. The run is read each time and decides. A pointer to a run that is no longer waiting for that person is ignored and removed.
- A run that was already waiting when this is released has no pointer. The requester asks for the issue again and is asked again. For a paused pull request, that request writes the pointer.

## Run (existing)

- **Removed**: `override_decision`, `warning_revision`.
- **Kept**: `resume_decision`, `duplicate_artifacts`, `plan_evidence`, and `watch.paused.head`.

| From | Event | To |
|---|---|---|
| none | Request, Plan not verified | none (refused, nothing stored) |
| none | Request, Plan verified, nothing exists | `queued` |
| none or stopped | Request, Plan verified, own stopped work exists | `awaiting_consent` |
| `awaiting_consent` | Requester resumes, Plan verified, nothing changed | `queued` |
| `awaiting_consent` | Requester resumes, something changed | `awaiting_consent` (asked again) |
| `awaiting_consent` | Requester resumes, Plan not verified | `awaiting_consent` (refused) |
| `queued` | About to begin, Plan evidence not verified | `blocked` |
| `paused` | Requester resumes, same head | `watching` |
| `paused` | Requester resumes, different head | `paused` (asked again) |

All other transitions are unchanged.
