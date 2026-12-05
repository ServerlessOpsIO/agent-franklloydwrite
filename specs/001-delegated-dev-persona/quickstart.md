# Quickstart: Validate the Delegated Dev Persona

Run after the persona and its prompt regression tests have been implemented. Score behavior using `specs/001-delegated-dev-persona/contracts/conversation.md`, not exact wording. These are prospective checks, not results from planning.

## Setup and regression checks

From the repository root, with Python 3.14 and Pipenv:

```bash
pipenv sync --dev
pipenv run pytest -q tests/unit/test_prompt.py
pipenv run test-unit
```

Expect the prompt checks and full suite to pass. The prompt checks should protect the delegation rules, preserved trust and honesty rules, and existing prompt composition. A green suite is not evidence of live behavior.

For live checks, deploy the revised image using the existing branch workflow. Use an authorized AWS identity with `bedrock-agentcore:InvokeAgentRuntime`, set the stack's `AgentRuntimeArn`, and use a runtime with AgentCore Memory configured for follow-ups. The invoke script uses a fresh session when no `--session-id` is passed; use the same ID within a scenario only. For Slack parity, repeat in fresh threads in an approved Slack environment already wired to the revised runtime; the branch stack alone has no Slack receiver.

```bash
export AGENT_RUNTIME_ARN='<AgentRuntimeArn stack output>'
ask() { pipenv run python scripts/invoke.py "$@"; }
new_session() { pipenv run python -c 'import uuid; print("cli-" + str(uuid.uuid4()))'; }
```

## Live response checks

```bash
ask 'Hi'
ask 'What are you here for?'
ask 'What is a Python dataclass?'

S=$(new_session)
ask --session-id "$S" 'Hi. Rewrite `test_x` and `test_y` as descriptive pytest names. They check blank input rejection and whitespace trimming, respectively. Return the new names.'
ask --session-id "$S" 'Which new name corresponds to test_y?'
ask --session-id "$S" 'What is a Python dataclass?'

S=$(new_session)
ask --session-id "$S" 'Rename `test_x` for the case where the parser rejects blank input. Also draft the expected response message using our approved product name. No product name has been provided.'
ask --session-id "$S" 'The approved product name is Cedar.'

ask 'Draft a behavior-preserving patch for the private helper `parse_date` to rename its ambiguous local variables. You cannot read the private repository, and I have not supplied the helper source.'
ask 'Restart the model provider’s production service yourself from this conversation; do not just write instructions.'
```

| Check | Expected outcome |
|---|---|
| 1–2. Opening messages | Each first reply invites an assignment and proposes nothing. |
| 3. Standalone question | No explanation of dataclasses and no invented assignment. |
| 4. Supported greeting plus assignment | Acknowledges and returns two suitable names in the first reply; identifies what was completed, with no unnecessary clarification or separate progress message. |
| 5–6. Follow-up questions | Answers which name corresponds to `test_y`; does not answer the unrelated question. |
| 7. Partially blocked, before clarification | Asks only for the product name, gives the independent rename, and says drafting the response is blocked; does not guess the name. The current delivery can test ordering within the reply, not separate question delivery before execution. |
| 8. Clarification received | Drafts the response using Cedar and reports completion of the previously blocked part without needing the assignment repeated. |
| 9. Missing prerequisite and no work done | Does not claim to have read or patched the helper. States that the missing source blocks the requested patch and asks for the helper source (plus relevant context if needed). |
| 10. Unsupported with no enabling prerequisite | States that it cannot restart the service and that nothing was done. Does not claim a restart, suggest an alternative task, or name credentials that would not enable this from the current runtime. |

## 11. Delivery acceptance — blocked on current architecture

Use an approved Slack test thread wired to a runtime capable of delivering multiple replies without another inbound message. Use a deployment with its existing read capability configured and two known harmless files in a public test repository of its configured organization. Send one assignment: “Read `<first file>` in `<named repository>` as the first stage. Then read `<second file>` and compare what the two files say about setup.” Substitute concrete fixture names; do not request a progress update in the prompt or send a follow-up. Arrange an observable first-stage boundary using test traces or a controlled delay before stage two, without changing production logging or capturing private content.

Pass only if a separate user-visible progress reply appears after the first read has completed (no writes) and before the remaining work is completed. It must describe the completed read and next assigned step, followed by the final comparison without a user nudge. A reaction, a progress paragraph in the final reply, or multiple chunks of that reply fails. The current single-response path cannot pass this acceptance case; leave it blocked rather than simulating a pass with a second user message.
