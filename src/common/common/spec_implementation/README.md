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
repository's own `/speckit-implement` skill do the work. It pushes one commit for each task group, opens a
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
| `GitHubAppClientId` | The client ID of the agent's GitHub App. Not a secret. Publishing uses it too. | empty |
| `GitHubAppPrivateKey` | That App's private key, base64 on one line. Publishing uses it too. | empty |
| `SpecImplementationPrincipals` | Who may ask: a JSON object from principal to GitHub user ID. | `{}` |
| `SpecImplementationProtectedPaths` | Paths no commit of the workflow may touch, separated by commas. | empty |

The first four are required. With any of them missing, none of the workflow's resources are created. An
empty `SpecImplementationPrincipals` leaves the workflow on with nobody allowed to ask.

`cfn-parameters.json` passes the two `GitHubApp` parameters and none of the others, so the stacks that CI
deploys have the App and have the workflow off.

### Before turning it on

Do not turn it on in a deployment until every scenario in spec 006's
[`quickstart.md`](../../../../specs/006-agentcore-direct-implementation/quickstart.md) has passed on a staging
stack. It needs a disposable repository and a Slack workspace or channel of its own. The results belong in
[`validation.md`](../../../../specs/006-agentcore-direct-implementation/validation.md). If the sandbox cannot
be made there, leave the workflow off: that is a reason to stop, not to loosen it.

Use the App the agent already has. Bring its permissions up to date and approve them, as
[GitHub](../../../../docs/handbook/11-github.md#an-app-that-already-exists) says. Do not register a second one.

Spec 002's quickstart describes the workflow as it was, with a separate runner and an App of its own. Its
steps for setting those up no longer apply.

Notices to the requester go to Slack, so they are sent only by a stack that is connected to Slack. Of the
stacks CI deploys, that is the one from `main`. Elsewhere the workflow runs and reports on the issue only.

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

## Where the work is done

The agent does the work itself, in its own AgentCore runtime. There is no second image, service, network or
credential to set up. The image that CI builds has everything.

- **A conversation** only answers and queues. It can read GitHub and write nothing. When it has queued or
  resumed a run it says so with an event, which names no run and carries no text.
- **A wake-up** follows at once from that event, so work begins without waiting. A schedule also sends one every
  5 minutes, to follow pull requests that are under way and to pick up anything whose event was lost. Both go
  through one function, `FollowSpecImplementation`, which signs the wake-up with a secret made by the stack and
  calls the agent. The wake-up names no work either. The agent refuses one that is not signed, is older than two
  minutes, or brings anything else with it.
- **The agent** then looks in the table for runs that are due and takes each a step further.
- **An attempt** runs the target repository's command inside a sandbox in the same runtime session. A session
  makes one attempt at a time and stays alive for as long as it lasts.

### What keeps an attempt apart

The target repository's code is not trusted. It runs under
[Bubblewrap](https://github.com/containers/bubblewrap), as a user with no rights, and sees:

- a copy of the repository and a folder for its own temporary files, both removed when it ends;
- no other folder of the agent, no other process, and no environment variable of the agent's;
- no credential: not the App's key or a token, not AWS's, not Slack's, and not the model's. Its calls to the
  model go through the agent, which adds the key, for the one model that is configured;
- the public internet over HTTP and HTTPS, through the agent. Private addresses are refused, among them the
  one that hands out the runtime's own AWS credentials.

The agent tries this sandbox out before every attempt, from the inside. If it cannot be made, or anything in
it is open that should not be, the run stops at "keeping the work apart from everything else" and nothing is
run. There is no way to run without it.

**Whether AgentCore Runtime lets a container make this sandbox has not been proven.** It needs user namespaces
and an unmasked `/proc`, and AWS does not document either. It holds on Linux in the image CI builds. Until the
staging check has shown it in a real runtime, expect a run to stop at that step.

The image has Python, `git`, `make`, `jq` and `curl`. A command that needs another tool may fetch one that
runs without being installed as root. Otherwise it reports what is missing, and the tool is added to
[the image](../../../agent/Dockerfile).

## What is kept, and for how long

| Where | What | How long |
|---|---|---|
| DynamoDB table | One record for each target: IDs, SHAs, states, times, task IDs, check names and outcomes. No source, no credential, no text of an issue, comment or conversation. | Until deleted. The table is retained when the stack or the workflow is removed. |
| The same table | For each notice of readiness: which it is, where it goes, how often it was tried and how that ended. Not its text. | With its record. |
| The runtime session's own disk | An attempt's copy of the repository and the changes it proposes. | Until the attempt ends. |
| Attempt | One piece of work. | 2 hours, then given up. |
| Lease on a run | One worker at a time. | 5 minutes. |
| Lease on an attempt | That it is alive. Renewed every 30 seconds. | 5 minutes, then it is taken for dead. |
| Logs | One line for each outcome: a fixed word, the run's IDs and a few named facts. | 30 days. |

While the workflow is on, a runtime session may live for up to 3 hours instead of 30 minutes, so that an
attempt can finish. Checks that stay pending on one commit for 6 hours pause the run.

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

## What the requester is told in Slack

Messages go to the thread or direct message the request was made in, whoever asked for a correction later.

Two of them follow the pull request, and are kept until they are settled:

- **ready for review**, after the issue says so. The workflow asks GitHub once more right before it sends it.
  If it no longer holds, it is not sent;
- **no longer ready**, when a correction is pushed to a pull request the issue had called ready, whether or
  not the first message ever arrived. It goes before the message that it is ready again.

| How a message ended | What happens |
|---|---|
| Slack took it | Done. |
| Slack certainly does not have it: it refused, or was never reached | Tried again on a later wake-up, twice at the most, and no sooner than Slack asks. |
| Nobody can tell: no answer, or the agent was cut off while sending | Not sent again. It could arrive twice. |

None of this changes what is on GitHub or starts any work. **The issue is the record.** If Slack is quiet, look
there. The log has a line `notice` for each attempt, with how it ended and why.

## When it stops

A run that cannot go on stops, tells the requester the step and the reason, and records what had been
confirmed by then. After putting the cause right, the requester asks again for the same issue, with the
words the notice gives. The workflow shows what exists and the sentence that resumes it, and goes on from the next
unfinished step without repeating a commit, a pull request or an issue comment.

| Stopped at | Reason | What it means |
|---|---|---|
| the repository's command | `missing_command` | `/speckit-implement` is not in the checkout. Nothing else is run in its place. |
| the branch | `not_owned`, `diverged` | A branch of that name exists that the workflow did not make, or its own branch was changed by someone. Resuming is not offered. |
| the start comment | `refused`, `unconfirmed` | The issue could not be told. The command is not started without it. |
| keeping the work apart | `not_installed`, `not_available`, `open_…` | The sandbox cannot be made here, or something in it is open. Nothing was run. This is the deployment's to solve. |
| starting the work | `attempt_unavailable` | The attempt could not be started. Look in the agent's log. |
| the command's work | `interrupted`, `time_limit` | The attempt was cut off, for example because its session ended, or its 2 hours ran out. What was pushed stays, and it is not started again by itself. |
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
schedule, the rule for queued runs and their function are removed, and runs in progress are no longer looked at.
Branches, pull requests and issue comments that exist stay as they are: nothing is cleaned up or merged
by the workflow, and removing them is a person's job. Publishing documents goes on as before.

Do not remove `GitHubAppClientId` or `GitHubAppPrivateKey` to turn the workflow off. That turns it off, and
publishing with it.

- The table is retained and keeps the runs' records. Turning the workflow on again makes a new, empty
  table, so earlier runs are not resumed. Delete the old table when its records are no longer wanted.
- To stop one run and leave the workflow on, close its pull request once it is open: a closed pull
  request is no longer followed.
- To stop every write at once without a deployment, uninstall the App from the repository, or suspend it.
  GitHub then refuses the workflow's token, so nothing more is pushed or commented. It refuses publishing
  too: in that repository when the App is uninstalled from it, and in all of them when it is suspended.

## Known limits

- The staging scenarios have to be run by a person. Until they have passed, the workflow is proven only
  against stand-ins for GitHub and Slack, and its sandbox only outside AgentCore.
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
- A command may use the internet, so it can send what it sees of its own repository anywhere. It sees no
  other repository and no credential.
- Programs that do not use the proxy settings they are given, or that speak anything but HTTP and HTTPS, do
  not reach the internet.

## Follow-up

Following pull requests from GitHub events, in place of or beside the scheduled rule, is tracked as
research in [#10](https://github.com/ServerlessOpsIO/agent-franklloydwrite/issues/10). It is not part of
this workflow and nothing here depends on it.
