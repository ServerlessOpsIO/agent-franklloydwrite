# CI/CD pipeline

## Workflow triggers

| Workflow | Automatic trigger | Manual trigger |
| --- | --- | --- |
| `.github/workflows/main.yml` (`Main`) | Push to `main` | `workflow_dispatch` |
| `.github/workflows/branch.yml` (`Branches`) | Push to any branch except `main` | `workflow_dispatch` |
| `.github/workflows/techdocs-docs.yml` (`Techdocs - Docs`) | Push to any branch that changes `docs/**` or `mkdocs.yml` | `workflow_dispatch` |
| `.github/workflows/techdocs-specs.yml` (`Techdocs - Specs`) | Push to any branch that changes `specs/**` | `workflow_dispatch` |

Pushes that change only `specs/**`, `docs/**`, `mkdocs.yml` or the two documentation
workflows do not run `Main` or `Branches`: both list those paths under `paths-ignore`. They
run the documentation workflows instead. There is no
`pull_request` trigger.

## Jobs

`Main` and `Branches` run the same three jobs. **Both deploy**: every branch that runs the workflow
gets its own stack.

### `build_infra`

Runs `sam validate --lint` and `sam build`, then stores the template artifact for the deploy
job.

### `build_container`

Runs on an arm64 runner (`ubuntu-24.04-arm`), because AgentCore Runtime runs arm64 images and
this builds one without emulation.

1. `ServerlessOpsIO/gha-setup-python@v1` installs Python 3.14, `pipenv` and the packages in
   the `Pipfile`. `pipenv run test-unit` then runs the unit tests. A failing test stops the
   image build and the deployment.
2. `kciter/aws-ecr-action@v4` builds `src/agent/Dockerfile` with the repository root as the
   context, creates the ECR repository `<owner>/<repository>` in the CI/CD account if needed,
   pushes the tags below, and applies `.github/workflows/ecr-policy.json`.

| Workflow | Image tags pushed |
| --- | --- |
| `main.yml` | `latest`, branch slug, short SHA, full SHA |
| `branch.yml` | branch slug, short SHA, full SHA |

### `deploy`

Needs both build jobs and uses the GitHub environment `production`.
`ServerlessOpsIO/gha-deploy-aws-sam@v1` deploys the stack `<repository>-<branch slug>` to the
account in `DEPLOYMENT_ACCOUNT_ID`, resolving `cfn-parameters.json` and `cfn-tags.json`.

The deployment always uses the **full commit SHA** tag. A new tag per commit is what makes
CloudFormation see a change and publish a new runtime version, so every deploying commit
publishes one, including commits that do not change the agent.

## The documentation workflows

Two workflows build documentation and publish it to the bucket Backstage reads TechDocs
from. Neither builds, tests or deploys the agent.

| Workflow | Builds | Publishes as |
| --- | --- | --- |
| `Techdocs - Docs` | `docs/`. It generates a `mkdocs.yml` unless the repository has one. | The TechDocs of the entity in the root `catalog-info.yaml` |
| `Techdocs - Specs` | Each directory under `specs/` that has a `spec.md`. A push builds only the specs it changed. | The TechDocs of the entity in that directory's own `catalog-info.yaml` |

Both render Mermaid diagrams at build time, and fail when a diagram does not render.

They publish with a role in the CI/CD account, where the bucket is, so they use the
`AWS_CICD_ACCOUNT_ID` secret and not `DEPLOYMENT_ACCOUNT_ID`. They also use the variable
`TECHDOCS_BUCKET`: the name of the S3 bucket TechDocs are
stored in. It is a variable of the GitHub organization, so there is nothing to set in this
repository. If the publish step fails saying the variable is not set, the organization's
variable is not shared with this repository.

**They publish from every branch.** A push to a branch that changes `docs/**` replaces the
component's published documentation with that branch's, until `main` is next published.
Run `Techdocs - Docs` by hand on `main` to put it back.

The two files come from the workflows in the `backstage-app` repository, with one
difference: there the bucket is in the account the project deploys to, and here it is in
the CI/CD account. Keep that difference when taking changes from there.

## Branch stacks

A branch deployment creates a separate runtime and memory named after the branch.

- The runtime name `<component>_<branch>` must be 48 characters or fewer. A longer branch name
  fails the deployment.
- Nothing deletes a branch's stack when the branch is deleted. Remove it yourself:

  ```bash
  aws cloudformation delete-stack --stack-name <repository>-<branch slug>
  ```

- Images accumulate in the ECR repository; there is no lifecycle policy.
- The image is not patched automatically. A rebuild picks up the current base image.
