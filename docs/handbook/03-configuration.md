# Configuration

## Deployment prerequisites

Do these once before the first deployment.

1. **An Anthropic API key.** The `ANTHROPIC_API_KEY` secret must be available to this
   repository. It holds a key of an Anthropic organization that may use the configured
   model. The deployment puts it in AWS Secrets Manager, and the agent reads it from there.
2. **Data leaving AWS.** The agent sends each conversation to the Anthropic API over the
   internet, not to a model inside the AWS account. The AWS organization's region
   restrictions do not apply to that call. Confirm that this is acceptable for what people
   will tell the agent, and under which terms the key's organization keeps data.
3. **Transaction Search.** Enable CloudWatch Transaction Search in the deployment account and
   region. Without it the agent's traces are not delivered. This is an account-level setting,
   so it is not in the template.
4. **Image registry secret.** The `AWS_ECR_REPO` secret must be available to this repository.
   It holds the CI/CD account's registry host, for example
   `123456789012.dkr.ecr.us-east-1.amazonaws.com`.
5. **The hosted zone.** The Parameter Store parameter `/org/dns/ZoneId` must hold the ID of
   the Route 53 hosted zone that `franklloydwrite.agents.platform.serverlessops.io` belongs to, in the deployment account.
6. **Slack secrets.** The GitHub secrets `SLACK_SIGNING_SECRET` and `SLACK_BOT_TOKEN` must
   exist before the Slack receiving service is deployed. The Slack app's setup stores both;
   see [The Slack app](08-slack-app.md#first-time-setup). Without them `Main` deploys the
   agent alone.

The `AWS_CICD_ACCOUNT_ID` secret is expected from the organization, and `DEPLOYMENT_ACCOUNT_ID`
was set on this repository when it was created.

## Deployment parameters

`cfn-parameters.json` supplies the template's parameters. The deploy action resolves the
`$env.` and `$secrets.` references when it runs.

| Parameter | Value | Purpose |
| --- | --- | --- |
| `Domain`, `System` | `platform`, `engineering-agents` | Where the agent belongs in the organization's catalog |
| `Component` | Repository name slug | Start of the runtime name |
| `CodeBranch` | Branch slug | Rest of the runtime name |
| `ContainerRepo` | `AWS_ECR_REPO` secret | Registry host of the agent image |
| `ContainerOrg` | Repository owner slug | First part of the image repository name |
| `ContainerImage` | Repository name slug | Second part of the image repository name |
| `ContainerTag` | Commit SHA | Image tag to run |
| `ModelId` | `claude-opus-5-5` | The Claude model the agent uses, by its name on the Anthropic API |
| `AnthropicApiKey` | `ANTHROPIC_API_KEY` secret | The key the agent calls the Anthropic API with |
| `ReasoningEffort` | `default` | How much the model reasons before answering |
| `MaxPromptChars` | `16000` | Longest prompt the agent accepts. Raised from the default so a Slack thread's earlier messages fit. It applies to every caller of the agent. |
| `Hostname` | `franklloydwrite.agents.platform.serverlessops.io` | Hostname Slack sends events to |
| `DnsZoneId` | `/org/dns/ZoneId` | Name of the Parameter Store parameter holding the hosted zone's ID |
| `SlackSigningSecret` | `SLACK_SIGNING_SECRET` secret | The Slack signing secret. Hidden; kept in Secrets Manager by the stack. |
| `SlackBotToken` | `SLACK_BOT_TOKEN` secret | The Slack bot token. Hidden; kept in Secrets Manager by the stack. |

These parameters have defaults in `template.yaml`. Add them to `cfn-parameters.json` to
override one:

| Parameter | Default | Purpose |
| --- | --- | --- |
| `MaxPromptChars` | `4000` | Longest prompt accepted |
| `LogLevel` | `INFO` | Agent log level |
| `MemoryEventExpiryDays` | `14` | Days a conversation's messages and its session record are kept, and so how long a session can be picked up again. Also how old a Slack thread may be before FrankLloydWrite asks for a new one, and so how long a session in a thread has to finish. |
| `GitHubOrg` | `ServerlessOpsIO` | The GitHub organisation whose public repositories the agent may read. It reads no other. Set it to an empty string and the agent reads none. |
| `GitHubAppClientId` | from the variable `X_GITHUB_APP_CLIENT_ID` | The client ID of the agent's GitHub App. Empty turns off publishing and spec implementation. |
| `GitHubAppPrivateKey` | from the secret `X_GITHUB_APP_PRIVATE_KEY_B64` | The app's private key, base64 on one line. Hidden; kept in Secrets Manager by the stack. Empty turns off publishing and spec implementation. See [GitHub](11-github.md). |

`ModelId` has no default in `template.yaml`, so it must be set in `cfn-parameters.json`. It
must be the name of a Claude model on the Anthropic API, which starts with `claude-`, such
as `claude-opus-5-5`. The rest of the name is not checked, so a mistyped value deploys and
then fails at the first request.

No IAM permission is about the model: whether the agent may use it is decided by the API
key. `AnthropicApiKey` must not be empty, and a deployment without the secret is refused.
The key is kept in a Secrets Manager secret of the stack, which only the agent's execution
role is allowed to read. To replace the key, change the GitHub secret and deploy again.
The agent reads it once in the life of a runtime session, and again after the API refuses
it.

`ReasoningEffort` is one of `default`, `low`, `medium`, `high`, `xhigh` and `max`.
`default` sends nothing and leaves the choice to the SDK and the model. Reasoning is billed
as output, so a lower level costs less and answers sooner. A level the configured model
does not accept makes requests fail until it is corrected.

### The GitHub App and spec implementation

The agent has one GitHub App, and `GitHubAppClientId` and `GitHubAppPrivateKey` are its only
credentials. `cfn-parameters.json` already passes both, from this repository's variable and
secret. Two things use the app:

- **Publishing a session's document** is on wherever both values are given.
- **Implementing specs** (`sdd-implement`) also needs `SpecImplementationEnabled` set to
  `true`. The agent then has the `sdd-implement` skill and its tools; without it, neither.
  The template's default is `false`, and `cfn-parameters.json` passes `true`, so
  every stack CI deploys has it on: the one from `main` and one for each branch. Every full
  member of the connected Slack workspace may ask for work in every repository the app is
  installed on. Only the stack from `main` is connected to Slack. What to look at before
  turning it on, or before updating a stack that has it on, is in the
  [operator's page](../../src/common/common/spec_implementation/README.md#before-turning-it-on-and-before-updating-a-stack-that-has-it-on).

| To turn off | Do this | What stays on |
| --- | --- | --- |
| Spec implementation only | Set `SpecImplementationEnabled` to `false` in `cfn-parameters.json` | Publishing |
| Both | Remove the client ID or the key. Either one missing is enough | Reading public repositories, which uses no credential |

`SpecImplementationRepositories` and `SpecImplementationPrincipals` no longer exist. They
listed where the workflow may work and who may ask. Remove them from any parameter overrides
before deploying. Nothing takes their place.

`SpecRunnerTag` no longer exists: the agent does the work itself, and there is no runner
image to name. Remove it from any other set of parameters before deploying with it.

`SpecImplementationAppClientId` and `SpecImplementationAppPrivateKey` no longer exist. They
were for a second app, and the template does not know them. Remove them from any parameter
overrides before deploying. Nothing takes their place: the shared pair is enough.

## Environment variables

The runtime passes these to the agent: `MODEL_ID`, `ANTHROPIC_API_KEY_SECRET_ARN`,
`REASONING_EFFORT`, `MAX_PROMPT_CHARS`, `LOG_LEVEL`, `MEMORY_ID` and `GITHUB_ORG`.
Where the GitHub App is configured it also passes `GITHUB_APP_CLIENT_ID` and
`GITHUB_APP_KEY_SECRET_ARN`, which names the secret that holds the key and is not the key.
Add more under `EnvironmentVariables` in `template.yaml`.

`MODEL_ID` is required. The agent has no fallback model and does not start without it.
`REASONING_EFFORT` is optional; without it the model uses its own default.
`ANTHROPIC_API_KEY_SECRET_ARN` names the secret that holds the API key. Where it is not
set, as on your own machine, the agent uses the key in `ANTHROPIC_API_KEY`.

The SDK's program is started with the agent's environment. Variables whose names start
with `CLAUDE_` or `ANTHROPIC_` are settings of that program, so add one only on purpose.

Do not put secrets in environment variables. Keep them as GitHub secrets, pass them to the
template as `NoEcho` parameters, store them in AWS Secrets Manager from there, and grant
only the role that needs one permission to read it. The Slack secrets below are the example
to follow.

## Slack secrets in AWS

The Slack receiving service reads two secrets when it runs. Both come from GitHub secrets
at deployment; nothing is created by hand in AWS.

| Secret in the stack | From the GitHub secret | Read by | Used for |
| --- | --- | --- | --- |
| `SlackSigningSecretStore` | `SLACK_SIGNING_SECRET` | `ReceiveSlackEvent` | Checking that a request came from Slack |
| `SlackBotTokenStore` | `SLACK_BOT_TOKEN` | `AnswerSlackMessage`, `CleanUpSlackMessage` | Every call to Slack |

To replace one, change the GitHub secret and run **Main** again. See
[Replacing a secret](09-slack-messaging.md#replacing-a-secret).

## Slack app values

The `Slack app` workflow uses these repository-level GitHub values. None of them is in
`cfn-parameters.json` except the signing secret and the bot token, which the deployment
passes to the stack as described above. How each is created is in
[The Slack app](08-slack-app.md#first-time-setup).

| Name | Kind | Written by | Read by |
| --- | --- | --- | --- |
| `SLACK_SERVICE_TOKEN` | Secret | You | The `Slack app` workflow |
| `SLACK_GHA_STORE_TOKEN` | Secret | You | The `create` job of the `Slack app` workflow |
| `SLACK_APP_ID` | Variable | The creation run | The `Slack app` workflow |
| `SLACK_SIGNING_SECRET` | Secret | The creation run | The **Main** deployment, for the receiving service |
| `SLACK_CLIENT_ID` | Secret | The creation run | Nothing yet |
| `SLACK_CLIENT_SECRET` | Secret | The creation run | Nothing yet |
| `SLACK_BOT_TOKEN` | Secret | You, after installing the app | The `Slack app` workflow; the **Main** deployment, for the receiving service |

GitHub is the one place these are kept by hand. Only the `Slack app` workflow calls Slack's
app definition service.

## Tags

`cfn-tags.json` sets `org:domain` to `platform`, `org:system` to `engineering-agents` and
`org:component` to the repository's name on the stack's resources.
The deploy action adds `org:repo`, `org:branch` and `org:stackName`.
