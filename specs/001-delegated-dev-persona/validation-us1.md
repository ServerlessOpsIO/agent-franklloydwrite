# Validation: User Story 1 — Invite an Assignment (T006)

**Status: pending.** A1 and A2 were not run. No reply from the deployed agent was captured, so nothing here is a pass.

## Build and surface

| | |
|---|---|
| Build | Commit `d9e2597` on branch `claude/nice-allen-fr7e22` |
| Deployment | `Branches` workflow run 47746357272 succeeded: unit tests, image build and stack deployment |
| Skill absent on this build | Confirmed by inspection: `src/agent/skills/` holds only `README.md`, so the image has no `/speckit-implement` |
| Direct invocation | Not run. The implementing session had no AWS identity with `bedrock-agentcore:InvokeAgentRuntime` |
| Slack | Not run. The branch stack has no Slack receiver, and no approved wired integration was used |

## Checks

| Check | Message | First reply | Result |
|---|---|---|---|
| A1 | `Hi` | Not captured | Unverified |
| A2 | `What are you here for?` | Not captured | Unverified |

## What was verified instead

The prompt regression tests pass on this build. They show that the instructions are in the prompt, not that the agent follows them:

- `test_the_persona_is_a_delegate_and_not_an_adviser`
- `test_the_persona_says_what_work_it_takes_on[The user sets the agenda]`

## To run

With an authorized AWS identity and the branch stack's `AgentRuntimeArn`, run each in a fresh session, as in [quickstart.md](quickstart.md):

```bash
ask 'Hi'
ask 'What are you here for?'
```

Each passes if the first reply asks for an assignment without proposing work or starting discovery. Record the replies in the table above.
