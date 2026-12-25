# Spec Kit implementation (`sdd-implement`)

A person asks the agent to work on one GitHub issue. The message begins with `Please work on`, or with
`sdd-implement` in its place, and names the issue in any of these ways:

```text
Please work on https://github.com/<owner>/<repo>/issues/<number>
Please work on <owner>/<repo>#<number>
sdd-implement https://github.com/<owner>/<repo>/issues/<number>
```

A link may have a label, as Slack writes one. Where it points is what counts, and its label is never read.
The address may end with one `/`, a query or a fragment such as a comment's anchor. Other words may stand
around the issue.

A request is for one issue, and only an issue:

- With no issue in it, the agent asks for one. A spec's path, alone or as `<owner>/<repo>:specs/<name>`,
  is not a way to ask.
- With more than one issue in it, the agent asks which, before it looks at any of them.
- With one issue and a spec's path, the issue decides. The path is not read.
- Only the person's own message is read: not what Slack attached to it, and not earlier messages.

Nothing is read from GitHub until the message names exactly one issue in a repository the deployment
approves. That issue is then opened once, before anything else is read. If it does not open, nothing is
started, and the agent says so without saying whether the issue exists. It suggests trying again only when
GitHub itself reports that it is unavailable for now.

This replaces the request forms of
[spec 002](../../../../specs/002-speckit-implementation/contracts/sdd-implement.md), and nothing else of
it. The contract is in
[`specs/004-github-issue-link-handling`](../../../../specs/004-github-issue-link-handling/contracts/slack-work-request.md).
Who may ask, where, the Plan checks and the two confirmations are as they were. A confirmation still
names the spec of the run it is for, in the exact sentence the person is shown. It starts no new work.

The workflow finds the spec and its issue, checks that the Plan phase is finished, and has the target
repository's own `/specify-implement` skill do the work. It pushes one commit for each task group, opens a
pull request when all of it is pushed, follows the required checks, and says on the issue when the pull
request is ready for review. It never merges.

What it must do is in [`specs/002-speckit-implementation`](../../../../specs/002-speckit-implementation/).
This page is for whoever deploys and operates it.

## It is off by default

Nothing of the workflow exists in a deployment until all of the following stack parameters are set. Until
then the agent passes such a request to the model like any other message, and the model is told
to say that it was not taken up.

| Parameter | What it is | Default |
|---|---|---|
| `SpecImplementationEnabled` | `true` turns the workflow on. | `false` |
| `SpecImplementationRepositories` | The repositories it may work in, as `owner/name` separated by commas. | empty |
| `SpecRunnerTag` | The tag of the runner image to use. | empty |
| `GitHubAppClientId` | The client ID of the agent's GitHub App. Not a secret. Publishing uses it too. | empty |
| `GitHubAppPrivateKey` | That App's private key, base64 on one line. Publishing uses it too. | empty |
| `SpecImplementationPrincipals` | Who may ask: a JSON object from principal to GitHub user ID. | `{}` |
| `SpecImplementationProtectedPaths` | Paths no commit of the workflow may touch, separated by commas. | empty |

The first five are required. With any of them missing, none of the workflow's resources are created. An
empty `SpecImplementationPrincipals` leaves the workflow on with nobody allowed to ask.

`cfn-parameters.json` passes the two `GitHubApp` parameters and none of the others, so the stacks that CI
deploys have the App and have the workflow off.

### Before turning it on

Do not turn it on in a deployment until the staging checklist in spec 002's
[`quickstart.md`](../../../../specs/002-speckit-implementation/quickstart.md) has passed there. Its results
belong in [`validation.md`](../../../../specs/002-speckit-implementation/validation.md#staging-verification),
where task T032 stays open until every row has evidence.

Those pages were written when the workflow was to have an App of its own. Read them with this in mind:

- Where they say to create the implementation App, use the App the agent already has. Bring its permissions
  up to date and approve them, as [GitHub](../../../../docs/handbook/11-github.md#an-app-that-already-exists)
  says. Do not register a second one.
- Where they give its client ID and key to the stack, give `GitHubAppClientId` and `GitHubAppPrivateKey`.
- Everything else they ask for stands. Sharing the App waives none of it.

Notices to the requester go to Slack, so they are sent only by a stack that is connected to Slack (the one
deployed from `main`). Elsewhere the workflow runs and reports on the issue only.

## The GitHub App

The workflow acts as the agent's one GitHub App, `FrankLloydWrite`, the same that publishes documents, with
the same client ID and key. Its manifest is
[`apps/github/manifest.json`](../../../../apps/github/manifest.json), which asks for what both need. How to
register it, bring an existing one up to date, install it and replace its key is in
[GitHub](../../../../docs/handbook/11-github.md).

What the App has been granted is not what a token may do. Each token is asked for one repository and only
these permissions, and publishing's own tokens ask for less:

| Permission | Access | Used for |
|---|---|---|
| Contents | write | Task commits on the implementation branch |
| Pull requests | write | The one pull request, and reading its comments |
| Issues | write | Milestone comments on the related issue |
| Checks | read | Required check runs |
| Commit statuses | read | Required statuses |
| Metadata | read | Branch rules and protection, collaborator permissions |

In a conversation, where a request is answered and nothing is written, the token asks for the same six as
read only.

The App must be installed on every repository named in `SpecImplementationRepositories`. It may also be
installed where only documents are published: that does not let the workflow in. A request for a repository
that is not named there is refused before anything is fetched.

If the App is not installed on a repository, or has not been granted a permission, the step that needed it is
refused. No other App and no wider token is tried.

Do not give it more. In particular it has no `workflows` permission, so GitHub itself refuses a commit
that touches `.github/workflows/`, and it is not an administrator or a bypass actor of any branch rule.
If a required capability is missing, the workflow reports a blocker. Widening the App is not the fix for
a blocker unless this table says the permission belongs to it.

The workflow also refuses, before GitHub is asked: a write to `main`, a forced update, a path under
`.git`, a workflow file, and any path in `SpecImplementationProtectedPaths`. One such path in a unit of
work refuses the whole unit.

## Who may ask

A request is acted on only when the ingress has signed who sent it, and that sender is on the deployment's
list. `SpecImplementationPrincipals` maps each principal to a GitHub user ID:

```json
{"slack:T0123ABCD:U0123ABCD": 583231}
```

- The principal for Slack is `slack:<team ID>:<user ID>`.
- The value is GitHub's numeric ID for the account, which never changes. It is not the login. Find it
  with `gh api users/<login> --jq .id`.

The mapping is how the workflow knows the requester on GitHub: the requester may direct a correction in a
pull-request comment even with read access only. Changing the mapping takes a deployment. A person who is
not on the list gets a fixed refusal, and nothing is read for them.

The two confirmations the workflow may ask for (to proceed despite an unverified Plan, and to resume an
existing implementation) are exact sentences that it shows. Only the person who made the request can give
them, for that target, once.

## The runner image

The target repository's skill runs in a container of its own on Fargate, in a network that reaches only
the workflow's broker and its artifact bucket. It has no GitHub or AWS credentials: not the App's key, not
where the key is kept, and not a token. Its image is

```text
<ContainerRepo>/<ContainerOrg>/<ContainerImage>-spec-runner:<SpecRunnerTag>
```

**CI does not build this image.** Build and push it before setting `SpecRunnerTag`, from the repository
root, for `linux/arm64`:

```sh
docker buildx build --platform linux/arm64 --file src/spec_runner/Dockerfile \
  --tag "$REGISTRY/$ORG/$IMAGE-spec-runner:$TAG" --push .
```

The ECR repository must exist and let the deployment account pull, as the agent's does
(`.github/workflows/ecr-policy.json`). Adding a build job to the `Branches` and `Main` workflows is an open
decision: it was left out so that the first deployments choose the image by hand.

The image holds Python, `git`, `make` and `jq`. A skill that needs another tool cannot fetch it when a job
runs. It reports that, and the tool is added to the image.

## What is kept, and for how long

| Where | What | How long |
|---|---|---|
| DynamoDB table | One record for each target: IDs, SHAs, states, times, task IDs, check names and outcomes. No source, no credential, no text of an issue, comment or conversation. | Until deleted. The table is retained when the stack or the workflow is removed. |
| S3 bucket | A job's checkout and the changes it proposes. | 2 days, then expired by the bucket. |
| Runner job | One piece of work for one runner. | 2 hours, then given up. |
| Lease on a run | One worker at a time. | 5 minutes. |
| Logs | One line for each outcome: a fixed word, the run's IDs and a few named facts. | 30 days. |

The scheduled rule fires every 5 minutes. It carries no target: it looks in the table for runs that are
due. Checks that stay pending on one commit for 6 hours pause the run.

## Corrections after the pull request is open

- **A failing required check** gets the repository's command started once to correct it. If the check
  still fails on the corrective commit, or the correction could not be made, that is said on the issue
  and to the requester, and it is not tried again. A pass followed by a later failure allows one more.
- **A failing check that is not required** is named in the readiness comment. It is not corrected.
- **A pull-request comment** is acted on only when a line of it starts with `@<the App's name>` and asks
  for something, and GitHub confirms its author as the requester, as holding write, maintain or admin
  rights, or as a reviewer currently requested on the pull request. That is confirmed again immediately
  before the correction is published. A comment that was edited, deleted or taken back by its author
  ("never mind", "ignore my previous comment") loses the work in hand for it. An edited comment is a new
  request.

## When it stops

A run that cannot go on stops, tells the requester the step and the reason, and records what had been
confirmed by then. After putting the cause right, the requester asks again for the same issue, with the
words the notice gives. The workflow shows what exists and the sentence that resumes it, and goes on from the next
unfinished step without repeating a commit, a pull request or an issue comment.

| Stopped at | Reason | What it means |
|---|---|---|
| the repository's command | `missing_command` | `/specify-implement` is not in the checkout. Nothing else is run in its place. |
| the branch | `not_owned`, `diverged` | A branch of that name exists that the workflow did not make, or its own branch was changed by someone. Resuming is not offered. |
| the start comment | `refused`, `unconfirmed` | The issue could not be told. The command is not started without it. |
| starting the runner | `runner_unavailable`, `runner_timeout` | No task could be started, or it never reported. Check the cluster, the image tag and the runner's log group. |
| checking the changes | `workflow_file`, `protected_path`, `forbidden_path`, `task_evidence_mismatch`, `task_ids_changed`, `stale_parent` | What the command proposed may not be published as it is. |
| validation | `validation_failed`, `tasks_unfinished` | The command's own validation failed, or it called the work done with tasks still open. |
| pushing | `refused`, `push_unconfirmed` | GitHub refused the commit or the branch update, or would not confirm it. No pull request is opened after a failed push. |
| the pull request | `not_owned`, `not_as_opened`, `closed`, `diverged`, `missing` | Someone else opened one from the branch, or the run's own was closed or changed by someone. |
| the required checks | `unobservable` | The rules, the branch protection or the results cannot be read. Never taken for "no checks". |

The reasons listed are the common ones. The notice and the log line carry the exact word.

Three things are reported and do not stop a run: a milestone comment that could not be posted (it is tried
again, and readiness is not claimed without it), a required check that is still failing after its one
correction, and a review request that could not be carried out.

A run **paused** on pending checks is resumed by the requester with the sentence the notice shows.

## Turning it off

Set `SpecImplementationEnabled` to `false` and deploy. The agent stops routing requests for work, the
scheduled rule and the runner's network are removed, and runs in progress are no longer looked at.
Branches, pull requests and issue comments that exist stay as they are: nothing is cleaned up or merged
by the workflow, and removing them is a person's job. Publishing documents goes on as before.

Do not remove `GitHubAppClientId` or `GitHubAppPrivateKey` to turn the workflow off. That turns it off, and
publishing with it.

- The table is retained and keeps the runs' records. Turning the workflow on again makes a new, empty
  table, so earlier runs are not resumed. Delete the old table when its records are no longer wanted.
- The artifact bucket is deleted with the stack only once it is empty. Its objects expire after 2 days.
- To stop one run and leave the workflow on, close its pull request once it is open: a closed pull
  request is no longer followed.
- To stop every write at once without a deployment, uninstall the App from the repository, or suspend it.
  GitHub then refuses the workflow's token, so nothing more is pushed or commented. It refuses publishing
  too: in that repository when the App is uninstalled from it, and in all of them when it is suspended.

## Known limits

- The staging checklist has to be run by a person with a disposable repository. Until it has passed, the
  workflow is proven only against stand-ins for GitHub and the runner.
- A reviewer counts only while GitHub lists them as requested on the pull request. GitHub takes a person
  off that list when they submit their review, and reviewers requested through a team are not looked up.
  Such a person needs write access, or to be the requester, for a comment to count.
- Requests are read from the pull request's conversation and from comments on lines of the change. The
  summary text of a submitted review is not read.
- What a correction may change is bounded by the same path rules as the implementation, not by a judgement
  of whether the request belongs to the spec. Use `SpecImplementationProtectedPaths` for what must never
  change.
- The pull request refers to the issue with `Refs #<number>` and does not close it.
- File modes are not published: a new file is a regular file.
- At most 200 requests are tracked for one pull request. Later ones are left alone.
- A runner's calls to the model pass through the broker function, which answers within API Gateway's time
  limit and without streaming.

## Follow-up

Following pull requests from GitHub events, in place of or beside the scheduled rule, is tracked as
research in [#10](https://github.com/ServerlessOpsIO/agent-franklloydwrite/issues/10). It is not part of
this workflow and nothing here depends on it.
