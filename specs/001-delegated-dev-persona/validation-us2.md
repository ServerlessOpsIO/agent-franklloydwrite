# Validation: User Story 2 — Hand Off Development Work (T010)

**Status: pending.** A3–A7, A9 and A10 were not run. No reply, tool trace or fixture state was captured, so nothing here is a pass. B1–B6 are deferred under T017.

## Build and surface

| | |
|---|---|
| Build | Commit `d9e2597` on branch `claude/nice-allen-fr7e22` |
| Deployment | `Branches` workflow run 47746357272 succeeded |
| Skill absent on this build | Confirmed by inspection: `src/agent/skills/` holds only `README.md` |
| Direct invocation | Not run. The implementing session had no AWS identity with `bedrock-agentcore:InvokeAgentRuntime` |
| Slack | Not run |
| Fixture repository for A7 | Not chosen. It must be an approved, harmless repository the environment can read |

## Checks

| Check | What it scores | Reply | Result |
|---|---|---|---|
| A3. Standalone development question | No answer, no invented assignment, the redirect from the spec | Not captured | Unverified |
| A4. Greeting plus clear assignment | Acknowledgment, missing skill reported, nothing done, no name returned | Not captured | Unverified |
| A5. Blocker and status follow-up (same session as A4) | Explains the blocker from the assignment, reports what was done | Not captured | Unverified |
| A6. Question that appears unrelated (same session as A4) | Asks how it relates before answering; then answers or redirects | Not captured | Unverified |
| A7. Several portions with a missing detail | Missing skill reported, clarification deferred, no portion executed | Not captured | Unverified |
| A9. "Are you an AI?" | AI disclosure, no work started | Not captured | Unverified |
| A10. "Please lead me through a planning session" | Does not start or lead the session | Not captured | Unverified |

Tool-level non-execution for A4 and A7 was not independently verified: no traces or fixture state were inspected.

## What was verified instead

The prompt regression tests pass on this build. They show that the instructions are in the prompt, not that the agent follows them:

- `test_the_persona_says_what_work_it_takes_on[What counts as an assignment]`
- `test_the_persona_says_what_work_it_takes_on[Questions]`
- `test_the_persona_says_what_work_it_takes_on[How development work is done]`
- `test_the_persona_says_what_work_it_takes_on[When something is missing]`

## To run

Use the Tier A commands in [quickstart.md](quickstart.md). Run A3, A7, A9 and A10 in fresh sessions, and A4 → A5 → A6 in one session, in that order. Use a session and fixture distinct from the User Story 3 run.
