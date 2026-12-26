"""Implementing a Spec Kit spec for a person who asks: the `sdd-implement` workflow.

A person asks the agent for one GitHub issue, in their own words, and the model
hands it over with the skill's tools (src/agent/implementing.py). The workflow
opens it, finds the one spec that belongs with it, checks that the spec's Plan
phase is finished, and has the target repository's own `/speckit-implement`
skill do the work on a branch named after the issue's type and the spec. What
the skill produces is published one task group at a time, a pull request is
opened when all of it is pushed, and its checks are followed until it is ready
for review. The steps and their rules are in specs/002-speckit-implementation/,
and how a request reaches it is in specs/008-sdd-implement-skill/.

All of it happens in the agent, in parts that are kept apart:

- The **coordinator**, in this package, decides. It reads GitHub, keeps the
  run's state, and is the only part that writes to GitHub or tells the
  requester anything. In a conversation it only answers and queues. The work
  is done when the agent is woken up to look at what is due (`dispatch`): at
  once when a run was queued (`nudge`), and on a schedule. The function behind
  both (src/handlers/FollowSpecImplementation) sends a signed wake-up and
  nothing else.
- An **attempt**, in src/agent/attempt, does the work. It runs the target
  repository's skill in the same runtime session, inside a sandbox: on a copy
  of the repository, with no GitHub, AWS, Slack or model credentials and out
  of reach of the agent's own files and processes. It proposes changes; it
  publishes nothing. Where that sandbox cannot be made, no attempt is.
- The **executor**, in src/agent/direct_execution.py, stands between the two.
  It starts an attempt, answers the few things it may ask (`exchange`),
  carries its calls to the model and to the internet, and ends it.

What a requester is told of their pull request being ready, or no longer
being so, is kept until it is settled (`notices`).

The workflow is off unless a deployment turns it on (see README.md here).
Nothing in this package logs what a person wrote, what a repository holds, a
comment's text or a credential.
"""

import os

# What this workflow is called, in logs and in what it writes, and the one skill of the target repository that does
# the work. The skill's name is exact: nothing with a similar name stands in for it.
COMMAND = "sdd-implement"
TARGET_SKILL = "/speckit-implement"

ENV_ENABLED = "SPEC_IMPLEMENTATION_ENABLED"

# What an attempt is asked to do.
MODE_IMPLEMENTATION = "implementation"
MODE_CI_CORRECTION = "ci_correction"
MODE_REVIEW_CORRECTION = "review_correction"
MODES = (MODE_IMPLEMENTATION, MODE_CI_CORRECTION, MODE_REVIEW_CORRECTION)

# Where a run stands. See "Lifecycle" in specs/002-speckit-implementation/data-model.md.
AWAITING_CONSENT = "awaiting_consent"  # warned, or told of what exists; nothing is written
QUEUED = "queued"                      # may start; the next tick takes it up
IMPLEMENTING = "implementing"          # the skill is at work; commits are being published
WATCHING = "watching"                  # the pull request is open and its checks are followed
READY = "ready_for_review"             # reported ready; still watched for directed review
PAUSED = "paused"                      # waiting for the requester to say resume
BLOCKED = "blocked"                    # stopped on something a person must look at
CLOSED = "closed"                      # the pull request was closed or merged by someone
STATES = (AWAITING_CONSENT, QUEUED, IMPLEMENTING, WATCHING, READY, PAUSED, BLOCKED, CLOSED)
# A run in one of these still owns its target: no second run may start beside it.
ACTIVE = (QUEUED, IMPLEMENTING, WATCHING, READY, PAUSED)
# A run in one of these is taken up by a tick when it is due.
SCHEDULED = (QUEUED, IMPLEMENTING, WATCHING, READY)


def enabled():
    """Say whether this deployment has turned the workflow on."""
    return os.environ.get(ENV_ENABLED, "").strip().lower() in ("1", "true", "yes")


class Blocked(Exception):
    """A step cannot go on. It carries which step and why, as fixed words, and no text.

    step and reason are each one of a fixed few keys, so that a blocker can be
    logged and stored. detail holds only identifiers GitHub gave: a number, a
    branch's name, a commit's SHA, a check's name.
    """

    def __init__(self, step, reason, **detail):
        super().__init__(f"{step}: {reason}")
        self.step = step
        self.reason = reason
        self.detail = detail

    def as_dict(self):
        return {"step": self.step, "reason": self.reason, "detail": dict(self.detail)}
