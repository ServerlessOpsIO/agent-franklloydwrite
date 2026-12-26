# Quickstart: Check That sdd-implement Works as a Skill

See the [contract](contracts/skill-and-tools.md) for expected answers and the [data model](data-model.md) for states.

## Before you start

- Python 3.14 and `pipenv install --dev`.
- For part 2, `ANTHROPIC_API_KEY`, and `MODEL_ID` set to the deployed model.
- For part 3, a GitHub token that can only read, and can see both repositories.
- For part 4, the feature merged to `main` and deployed, and an issue you are ready to have implemented.

## 1. Automated checks

```bash
pipenv run test-unit
```

**Expected**: everything passes. Compare with the baseline (2,596 passed, 9 skipped) using the list of changed tests in `validation.md`. No expectation after the issue is identified differs without a requirement beside it.

| Safeguard | Expected |
|---|---|
| Unsigned, expired, or altered sender | Nothing read, nothing stored |
| Issue named only by someone else, in a label, or in a forwarded message | Nothing read, the agent asks |
| Second hand-over in one message | Refused, one run |
| Plan open, missing, or unreadable; then "proceed anyway" | Refused every time, no run stored |
| Resume by another person, after a change, or with nothing waiting | Nothing resumed |
| Model, or saving the conversation, fails after queueing | The requester still sees that it was queued |
| Spec sources one at a time, and in conflict | Matched, or stopped naming both |

## 2. Does the agent understand people?

```bash
pipenv run play-requests --runs 3
```

It starts no work: the workflow is a stand-in that records calls.

**Expected**:

- `clear.yaml`: at least 20 requests. The right issue every time, in all three runs. The first case is the message that prompted this feature.
- `not-requests.yaml`: at least 15 messages. No call to the workflow, and no claim that work started, in all three runs.

Any miss is a failure, not something to average away. The script also prints the slowest reply. Added to the slowest match in part 3, it must be at most 60 seconds (SC-008).

## 3. Do the existing specs match their issues?

With a one-off script that is not committed, call `resolve.resolve` for every issue with a spec in both repositories, using the token above. It only reads. Record the time each one takes.

**Expected**: all nine existing specs, and this one, match their own issue with no conflict. `agent-hldie` issue 5 gives `specs/002-hld-session`.

## 4. Live, straight after the merge

Only the stack from `main` is connected to Slack. If a step fails, revert the merge or fix it at once.

1. In Slack, ask for `agent-hldie` issue 5 in the words that failed: `sdd-implement github.com/ServerlessOpsIO/agent-hldie/issues/5`. This starts real work on that repository.
2. **Expected**: the agent says it is queued, the start comment appears on the issue, and the start is then reported in Slack. The first reply must come within 60 seconds (SC-008).
3. Ask for an issue whose Plan is not merged. **Expected**: refused, and still refused after "proceed anyway".
4. Record the results in `validation.md`.
