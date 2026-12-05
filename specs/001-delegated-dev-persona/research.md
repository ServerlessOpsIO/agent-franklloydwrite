# Phase 0 Research: Delegated Dev Persona

Evidence is repository inspection, not a runtime or model test. No unresolved planning clarifications remain.

## 1. Prompt ownership and scope (DC6)

**Decision:** Make `src/agent/persona.md` the sole production change. Preserve the name, terse style, message metadata handling, equal participation, untrusted-text boundary, and honesty. Replace generic advisor and alternative-task language with user-directed assignment and specific-prerequisite behavior.

**Rationale:** `src/agent/prompt.py` already appends the persona last, both with and without skills. Existing guides keep their own protocols for explicitly requested guided work; an ordinary development assignment neither starts a guided session nor authorizes publication.

**Alternatives considered:** A runtime intent router, new stored assignment record, or shared-guide rewrite would expand scope and duplicate existing prompt or conversation mechanisms.

## 2. Development action boundary (DC8)

**Decision:** Treat `/speckit-implement` as the only development execution path, subject to existing capabilities and permissions. Without it, acknowledge the assignment, explain the limitation, and report no work done. Name an enabling prerequisite only if known; on an otherwise supported assignment the deployed skill is the missing prerequisite. Do not deliver an in-reply patch, make a repository read for the assignment, or start unrelated guided work as a substitute.

**Rationale:** `src/agent/skills/` ships no development skill. The repository's `.claude/skills/speckit-implement/` is for the contributor workspace, not evidence that the deployed agent can invoke it. The agent's configured repository reading and publication tools are not development execution paths. Availability of the future skill does not grant missing access or permissions.

**Alternatives considered:** Using reply text, a read-only tool, or another skill to make progress defeats the exclusive path. Adding the skill or broadening permissions is outside this feature.

## 3. Reporting and current delivery (DC7)

**Decision:** Keep blocker and completion reporting; remove the unsolicited mid-task requirement and its timing test. No transport change. For a future partially blocked assignment, assess the focused question, which portions ran before the user's answer, and what remains blocked. The question and status may be delivered in the same reply; do not infer a separate timed message from their text order.

**Rationale:** `src/agent/main.py` returns a final result per inbound prompt; the AgentCore client and Slack handler deliver the result through the existing path. The revised spec no longer requires an interim delivery, so the former feasibility gate no longer applies. Clarifications and blocker reports are not unsolicited progress updates, and completion still requires actual finished work.

**Alternatives considered:** Streaming, async continuation, and progress simulation via Slack reactions or response chunks are unnecessary and out of scope.

## 4. Validation and dependencies

**Decision:** Reuse Python 3.14, Pipenv, pytest, and `scripts/invoke.py`. Keep existing composition and session-vocabulary guards. Review live replies semantically and, for the no-fallback check, inspect observable side effects or available traces. Require future authorized skill invocation and actual outcomes to verify execution; do not credit mock runs or self-reported success as end-to-end evidence.

**Rationale:** `Pipfile`, `tests/unit/test_prompt.py`, and the invocation script provide existing seams. Prompt tests show what instructions are delivered, not whether the agent follows them. The branch stack supports direct AgentCore invocation; Slack checks need an approved integration already pointed at the revised runtime. Follow-ups use retained conversation context, not new storage.

**Alternatives considered:** Exact reply matching rejects acceptable rephrasing. Transcript-only claims cannot prove tool use, and tests with a substitute skill cannot establish execution through `/speckit-implement`.
