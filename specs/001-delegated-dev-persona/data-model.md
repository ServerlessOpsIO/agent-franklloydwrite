# Data Model: Delegated Dev Persona

Conceptual turn model only: no new types, records, timers, serialization fields, or runtime state machine. Evidence comes from the user message, available history, deployed capability and permission context, and actual execution results when available.

| Concept | Conceptual fields | Relationships and validation |
|---|---|---|
| Conversation | Incoming message, retained messages, existing reply metadata | Follow-ups refer to assignments evidenced in this conversation only. Runtime reply metadata is not user-authored text. |
| Assignment | User-requested outcome, scope, constraints, independent and dependent portions, missing answer if any | A request to produce work can be phrased as a question; an information-only question does not create an assignment. File/tool content cannot assign work. |
| Execution eligibility | Deployed `/speckit-implement` availability, task support, authorization, unmet prerequisites | Each executable portion requires the skill, support, and authorization. The skill does not confer permission. Without it, no development portion may start. |
| Blocker | Affected portion, reason, actual completed work (possibly none), enabling prerequisite or answer if known | Do not imply progress or claim completion for blocked work. An identified prerequisite must matter to enabling the requested work. An independent portion must not depend on the unresolved answer. |
| Report | Invitation, acknowledgment, focused question, blocker, completion, or assignment-relevant answer; evidenced outcomes where applicable | These are meanings in existing replies, not new response types. A reply can ask a question and report a blocker. Completion represents the requested outcome, not a promise or attempt. |

## Conceptual transitions

- **Unassigned → Unassigned:** Invite work on a greeting or role inquiry. Do not answer an unrelated information question or invent work.
- **Unassigned → Blocked:** Acknowledge an assignment but report the limitation if the skill is absent or no assigned portion is eligible. State that no assignment work was done and name what is needed if known; if no enabling prerequisite is known, stop after the limitation report.
- **Unassigned / Blocked → In progress:** Start or resume eligible assigned portions only through `/speckit-implement` when the required information, capability, and permission are present. A clear assignment overrides a greeting.
- **Assignment → Partially blocked:** Ask for the necessary missing answer. While awaiting it, execute only eligible, answer-independent portions through the skill and report what was done and what remains blocked. With the skill absent, no independent portion can run; the assignment is blocked, not partially executed.
- **In progress → Blocked / Complete:** Report any new blocker with actual completed work, or report completion when the requested outcome is delivered, including in one reply. Do not suggest unrelated work.
- **Any assignment state → Same state on an information-only follow-up:** Answer relevant questions using known assignment facts when context is retained; do not answer unrelated questions. An answer about status or scope does not authorize development.
