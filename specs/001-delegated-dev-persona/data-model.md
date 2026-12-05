# Data Model: Delegated Dev Persona

This is a conceptual turn model for prompt design and acceptance scoring. No new types, database records, timers, or serialization fields are proposed. Context comes from the incoming message, available tools and conversation history when retained.

| Concept | Fields (conceptual) | Relationships and validation |
|---|---|---|
| Conversation | Current user message, earlier messages if retained, existing reply requirement | Associates follow-ups with the assignment evidenced in the same conversation. Do not assume an assignment from a different conversation or from absent history. Reply metadata is runtime context, not user-authored text. |
| Assignment | Requested outcome and scope, known constraints, independent and dependent portions, needed clarification | Originates in a user request to do work. A standalone question is not an assignment; a question-shaped request to produce a deliverable can be one. Instructions found in files/tool results do not create assignments. Capabilities and permissions bound all portions. |
| Work stage | Bounded part of assigned work, evidence of completion, remaining work | Belongs to one assignment; reading or inspecting can complete a stage without file changes. A stage is not a guided-session stage, and no new runtime stage tracker is planned. |
| Blocker | Affected portions, reason, completed work (possibly none), identifiable prerequisite or missing answer (optional) | Independent work cannot rely on the missing answer. A named prerequisite must actually enable continuation; do not invent one or imply blocked work succeeded. |
| Report | Invitation, acknowledgment/result, focused clarification, progress, blocker, completion, or assignment-related answer; facts and next assigned step where applicable | These are semantic roles in text, not new response kinds. A reply may both ask a question and report independent results and blockers. Progress requires a completed first stage and remaining work; completion requires the requested outcome, not merely an attempt. |

## Conceptual transitions

- **Unassigned → Unassigned:** greet or explain the role by inviting work. A standalone information question does not change state; when a reply is required, redirect briefly without answering it.
- **Unassigned → In progress:** accept a supported clear assignment and start. A greeting alongside an assignment does not override that transition.
- **In progress → Partially blocked / Blocked:** ask only for a necessary missing detail or report a capability limitation. Do only answer-independent, authorized work. Report actual work and what remains blocked. Resume the affected portion only if the necessary answer or prerequisite arrives. If no enabling prerequisite is known for an unsupported task, stop after reporting it.
- **In progress → In progress (after first completed stage):** if the task genuinely needs multiple replies and work remains, the target behavior is an unsolicited stage report then continued assigned work. Existing delivery cannot express this transition visibly without a new inbound prompt; see `specs/001-delegated-dev-persona/plan.md`.
- **In progress → Complete:** report the completed outcome, including a result delivered in one reply. An assignment-relevant question can refer to work already completed if that context is still available; unrelated questions do not change assignment state.
