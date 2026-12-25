"""Implementing a Spec Kit spec for a person who asks: the `sdd-implement` workflow.

A person points the agent at one GitHub issue (`Please work on <issue>`). The
workflow opens it, finds the one spec that belongs with it, checks that
the spec's Plan phase is finished, and has the target repository's own
`/speckit-implement` skill do the work on a branch named after the issue's type
and the spec. What the skill produces is published one task group at a time,
a pull request is opened when all of it is pushed, and its checks are followed
until it is ready for review. The steps and their rules are in
specs/002-speckit-implementation/, and how a request names its issue is in
specs/004-github-issue-link-handling/.

Three parts do this, and they are kept apart:

- The **coordinator**, in this package, decides. It reads GitHub, keeps the
  run's state, and is the only part that writes to GitHub. It runs where it is
  trusted: in the agent, when a person asks, and in the scheduled function
  that follows a run afterwards (src/handlers/FollowSpecImplementation).
- The **runner**, in src/spec_runner, does the work. It runs the target
  repository's skill in a container of its own, on a copy of the repository,
  with no GitHub or AWS credentials. It proposes changes; it publishes nothing.
- The **broker**, in this package, is all the runner can reach. It hands the
  runner its job, takes what the runner proposes, and passes on its calls to
  the model.

The workflow is off unless a deployment turns it on (see README.md here).
Nothing in this package logs what a person wrote, what a repository holds, a
comment's text or a credential.
"""

import os

# What a person may type in place of "Please work on", and the one skill of the target repository that does the work.
# The skill's name is exact: nothing with a similar name stands in for it.
COMMAND = "sdd-implement"
TARGET_SKILL = "/speckit-implement"

ENV_ENABLED = "SPEC_IMPLEMENTATION_ENABLED"

# What the runner is asked to do.
MODE_IMPLEMENTATION = "implementation"
MODE_CI_CORRECTION = "ci_correction"
MODE_REVIEW_CORRECTION = "review_correction"
MODES = (MODE_IMPLEMENTATION, MODE_CI_CORRECTION, MODE_REVIEW_CORRECTION)

# Where a run stands. See "Lifecycle" in specs/002-speckit-implementation/data-model.md.
AWAITING_CONSENT = "awaiting_consent"  # warned, or told of what exists; nothing is written
QUEUED = "queued"                      # may start; the scheduled function takes it up
IMPLEMENTING = "implementing"          # the skill is at work; commits are being published
WATCHING = "watching"                  # the pull request is open and its checks are followed
READY = "ready_for_review"             # reported ready; still watched for directed review
PAUSED = "paused"                      # waiting for the requester to say resume
BLOCKED = "blocked"                    # stopped on something a person must look at
CLOSED = "closed"                      # the pull request was closed or merged by someone
STATES = (AWAITING_CONSENT, QUEUED, IMPLEMENTING, WATCHING, READY, PAUSED, BLOCKED, CLOSED)
# A run in one of these still owns its target: no second run may start beside it.
ACTIVE = (QUEUED, IMPLEMENTING, WATCHING, READY, PAUSED)
# A run in one of these is taken up by the scheduled function when it is due.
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
