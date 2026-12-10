# Validation: Rename Agent to FrankLloydWrite

What was done and checked for this feature, and what is still open. It follows [`tasks.md`](tasks.md)
and [`quickstart.md`](quickstart.md).

This page holds only what can be read from the repository. Evidence from Slack, GitHub app settings,
Backstage and AWS belongs in the restricted location chosen in T002, not here: this repository is public.

## Phase 1: Setup

| Task | State | Note |
|---|---|---|
| T001 | Done | Python 3.14.6 in the Pipenv environment from the checked-in lock file, SAM CLI 1.174.1, Git. No dependency was added or changed. Before any change: `pipenv run test-unit` 1718 passed, 5 skipped; `pipenv run slack-app check` passed; `sam validate --lint` valid. |
| T002 | Open | Coordinating the operators and choosing where the evidence is kept is a person's work. The repository changes are prepared as one pull request so that the rename reaches `main` in one merge, with the deployment configuration and both app definitions together. The Slack workflow is not paused or changed. |

The AWS CLI is not installed where the repository changes were made, and no AWS, Slack, Backstage or
GitHub organization access was available there. Every task that needs one of those is marked open below.
