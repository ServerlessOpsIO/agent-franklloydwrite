# Phase 0 Research: Delegated Dev Persona

Repository inspection is the evidence for these decisions; no live runtime or model behavior was tested in planning.

## 1. Prompt ownership and scope

**Decision:** Implement the role and conversational behavior in `src/agent/persona.md`. Keep `src/agent/prompt.py` unchanged; it already reads the persona and appends it last to the system prompt, including when no skills are loaded. Preserve the agent name, plain style, reply metadata handling, equal participation, untrusted-text boundary, and honesty about capability and results. Replace the current general advice and generic “what you can do instead” instructions with the assignment and specific-prerequisite rules.

**Rationale:** The shipped skills directory has no development skill. The policy applies to an ordinary conversation and does not need a classifier, skill, new tools, or a persistence change. Where optional guides are installed, a delegated task must not implicitly launch a guided session or produce an unsolicited follow-up offer; explicitly requested guided work and required permission/confirmation steps retain their existing protocols.

**Alternatives considered:** Adding a development skill or runtime intent router would expand scope and duplicate the existing prompt mechanism; changing guided-session policy wholesale would affect workflows unrelated to the feature.

## 2. Action and permission boundary

**Decision:** Demonstrate direct execution with in-reply development deliverables (for example, rewriting supplied test names), and optionally an authorized read-only repository assignment when configured. Use existing conversation history for follow-ups. Never infer repository or shell write access from the agent identity; name a concrete prerequisite only when it enables the assigned outcome using an actual supported path.

**Rationale:** `src/agent/main.py` configures SDK tools and permissions explicitly and disables the SDK's local machine tools. `src/agent/repositories.py` provides restricted public repository reading under the configured organization; `src/agent/publishing.md` documents publication of finished session documents, not general code edits or merges. `src/agent/main.py` and `src/agent/memory.py` already support resumed conversations when memory is configured.

**Alternatives considered:** Giving generic implementation instructions instead of producing the requested deliverable fails FR-002. Adding shell/repository write access, using publication tools as general development tools, or implementing `/speckit-implement` exceeds scope. A separate assignment store is unnecessary for persona-only behavior.

## 3. Progress delivery feasibility

**Decision:** Specify stage-based reporting as the desired persona rule but mark its delivery gate **ERROR / blocked**. Do not implement new transport, background execution, or scheduling under the persona-only scope.

**Rationale:** `src/agent/main.py` consumes SDK messages internally in `_say` and returns one final result per inbound prompt. The Slack client in `src/common/common/slack/agentcore.py` reads one JSON reply; `src/handlers/AnswerSlackMessage/function.py` posts that reply and cleans up the reaction. The reaction cannot report what was done and what comes next. No path was found to emit a visible interim reply at the first completed work stage and then continue the same assignment without another inbound message. A focused question, completed independent result, and blocked status can be packaged in that order in one reply today; the question cannot reach the user before that independent work runs if FR-003 is interpreted as requiring separate delivery first.

**Alternatives considered:** Including “progress” in the final answer, counting the eyes reaction, counting split chunks, or requiring a user nudge does not meet FR-004/SC-003. Streaming with incremental Slack delivery or an asynchronous continuation path would require separate approval and design; neither is selected here.

## 4. Validation and dependencies

**Decision:** Reuse Python 3.14, Pipenv, pytest and the existing AgentCore invocation script. Use structural prompt assertions for prompt-policy and composition regressions, plus human-scored transcript checks against the deployed model for behavior. Keep timing acceptance separate from ordinary response scoring.

**Rationale:** `Pipfile`, `tests/unit/test_prompt.py`, and `scripts/invoke.py` already provide these seams. Prompt tests can assert policy presence but cannot prove the model follows it. SDK fakes or returning synthetic progress text cannot prove user-visible stage timing. Branch stacks expose the AgentCore runtime without the Slack receiver; validate Slack in an approved environment already wired to the revised runtime.

**Alternatives considered:** Exact-string acceptance would reject valid rephrasing; unit-only validation would miss model behavior and the delivery gap. New dependencies, persistence, and protocol fields are not needed for the feasible work.
