# Quickstart: Validate the FrankLloydWrite Rename

Run this guide during implementation and after rollout, not on the planning-only checkout. Use the [surface contract](contracts/identity-surfaces.md) for expected values and the [data model](data-model.md) for before/after invariants.

## 1. Prerequisites and baseline

- Work from the renamed checkout. Use Python 3.14, Pipenv, AWS SAM CLI, Git, and AWS CLI; use `curl` or browser network tools for links. For live checks, use authorized read access to the designated deployment account/region, GitHub organization, Backstage and the Slack workspace. Coordinate live changes with the app and catalog owners. Use an existing Slack user for the smoke test.
- Before publication or app edits, inventory all agent-related GitHub apps and installations, not just the two tracked manifests. Capture the Slack and GitHub baseline fields from the data model. Record non-secret evidence in an appropriate restricted location. Confirm Backstage's target System and Domain exist and resolve, and verify current DNS/stack ownership in the designated account before the rollout.

## 2. Local validation before release

From the repository root, after the identity edits:

```bash
pipenv install --dev
pipenv run test-unit
pipenv run slack-app check
pipenv run github-app manifest
python3 -m json.tool apps/github/implementation-manifest.json
sam validate --lint
```

Expect the unit suite, Slack offline check and SAM validation to pass. Confirm Slack labels and event URL in the manifest/settings (and built Slack manifest), check that both GitHub manifests have the names and direct project links in the contract, and compare config diffs to the original grants and event settings. `github-app manifest` only prints the primary manifest. Do not use either app creation path.

Run a tracked-content audit, expanding patterns or checking manually where identity is generated or reformatted:

```bash
git grep -inE 'test[[:space:]_-]*r?[[:space:]_-]*claude|slack[[:space:]_-]*ai[[:space:]_-]*agent'
```

Review every hit by context. Expected residuals are descriptions of the former name such as this audit guidance and historical spec records; no remaining hit may present the old identity as current. Verify that earlier spec catalog relationships are unchanged in the diff. Check the current feature's catalog relationship separately. A no-match grep alone is not proof that every active surface was updated.

## 3. Check the stack before enabling the new Slack URL (FR-006 / SC-005)

Stage the release so `Main` can deploy without triggering an in-place Slack URL switch before the new receiver is ready. Keep `apps/slack/` unchanged on `main` for the deployment stage. Use the existing Main workflow in the designated account, independently of Slack. With AWS CLI already configured for that account and region:

```bash
aws sts get-caller-identity --query Account --output text
aws cloudformation describe-stacks --stack-name agent-franklloydwrite-main \
  --query 'Stacks[0].{Name:StackName,Status:StackStatus,Hostname:Parameters[?ParameterKey==`Hostname`]|[0].ParameterValue}' \
  --output table
```

Expect the designated account, the contract's exact stack and hostname, and a successful stable stack status. Confirm DNS resolves, TLS is valid, and the deployed Slack receiver is reachable. In a browser or with `curl` the route may reject an unsigned request; a bare GET does not prove signed event delivery. If there are conflicting live resource owners, stop and reconcile with the deployment owner rather than deleting any stack or changing accounts as part of the rename.

## 4. Verify the four live surfaces (SC-001)

1. **GitHub docs (SC-002):** Open the published README and handbook on `main`. Confirm the new display label and inspect the original targets of project links before navigating. For a public URL use `curl -sSI '<link-from-page>'` or inspect the first response in browser network tools. A link typed with the old repository slug fails even if its final destination is correct. For protected pages check in an authenticated browser.
2. **Backstage (SC-003):** Confirm catalog ingestion has refreshed the root Component and that `Techdocs - Docs` published from `main` to the new key. If needed, dispatch a current `main` TechDocs run and have the catalog owner reconcile stale/duplicate registrations without editing the older spec relationships. Search by old and new names, open the single current component, follow the System and Domain chain, open the GitHub repository and read the published Docs tab. A new component with missing docs or a stale second listing is a fail.
3. **Slack (SC-004/005):** After step 3, publish the Slack files to `main` and use the `Slack app` workflow's `apply` run on the recorded ID (if necessary, dispatch `apply` on `main`). In the existing app settings confirm the event subscription and complete Slack's manual URL verification if prompted, per `docs/handbook/08-slack-app.md`. Inspect the installed app and as an existing user send “What is your name?” without reinstalling or authorizing anything. Check the reply's bot display name and self-identification. Compare the installed scope set, identity and access to the baseline. If the new Slack app cannot verify its event URL or deliver a reply, mark acceptance blocked. Fix the new deployment and retry verification or delivery, as applicable, without widening scopes, permissions, or access. Do not fall back to the deleted deployment.
4. **GitHub apps (SC-002/004):** After the authorized owner updates labels and links in place, inspect the organization app and installation settings/listings. Compare every app with its baseline and open each project link from its original target. Do not ask any agent app to post, commit, open a PR, edit an issue or take any other action as evidence.

Log pass, fail or blocked for each of the four surfaces plus the deployment check, along with links or sanitized observations. Accept only when there are zero active stale references, zero old-name project redirects, exactly one current Backstage component, and zero changes to existing installations, permissions or repository access.
