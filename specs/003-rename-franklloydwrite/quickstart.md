# Quickstart: Validate the FrankLloydWrite Rename

Run this guide during implementation and after rollout, not on the planning-only checkout. Use the [surface contract](contracts/identity-surfaces.md) for expected values and the [data model](data-model.md) for before/after invariants.

## 1. Prerequisites and baseline

- Use Python 3.14, Pipenv, AWS SAM CLI, Git, and AWS CLI. Coordinate authorized deployment, app, and catalog owners. Confirm the target AWS account/region, DNS and stack ownership, and Backstage System and Domain.
- Before Tom deletes the existing Slack and GitHub apps, inventory all installations, including apps not tracked in Git. Capture the data model's baseline fields, including roles, permissions, scopes, and access. Keep non-secret evidence in a restricted location. New app and installation IDs are expected; access must match the baseline. Use an existing Slack workspace user for the smoke test.

## 2. Local validation before release

Validate the combined candidate before the single implementation merge:

```bash
pipenv install --dev
pipenv run test-unit
pipenv run slack-app check
pipenv run github-app manifest
python3 -m json.tool apps/github/implementation-manifest.json
sam validate --lint
```

Check the Slack manifest/settings (including the built manifest) for the exact labels and URL and the same scopes and event types. Check both GitHub manifests for the contract names and direct project links and unchanged permission and event settings. `github-app manifest` prints only the primary manifest; do not create live apps as part of offline validation.

Audit tracked content, extending the search where identifiers are generated or reformatted:

```bash
git grep -inE 'test[[:space:]_-]*r?[[:space:]_-]*claude|slack[[:space:]_-]*ai[[:space:]_-]*agent'
```

Review hits in context. Historical records and genuine Claude model/SDK references are not stale identity. Check the current spec catalog relationship and confirm earlier relationships are unchanged. No search hits alone does not prove all active surfaces were updated.

## 3. Merge once and check receiver readiness before Slack sign-off (FR-006 / SC-005)

Merge the complete rename to `main` once, including renamed deployment configuration, app definitions, and matching tests. `Main` performs a fresh deployment in the designated account. Do not pause Slack apply or hold back the Slack files. Slack apply can run before the receiver is ready (F1 remains open); a workflow run is not acceptance evidence on its own.

With AWS CLI configured for the designated account and region:

```bash
aws sts get-caller-identity --query Account --output text
aws cloudformation describe-stacks --stack-name agent-franklloydwrite-main \
  --query 'Stacks[0].{Name:StackName,Status:StackStatus,Hostname:Parameters[?ParameterKey==`Hostname`]|[0].ParameterValue}' \
  --output table
```

Verify the designated account, the contract's exact stack and hostname, successful stable status, and deployed classification parameters and tags for `platform` / `engineering-agents`. Verify DNS resolution, valid TLS, and reachability on the expected Slack receiver route before Slack sign-off. An unsigned response can show reachability but does not prove signed delivery. Stop and reconcile conflicting resource ownership rather than deleting stacks or changing accounts.

## 4. Verify the four live surfaces (SC-001)

1. **GitHub docs (SC-002):** Open the published README and handbook on `main`. Confirm the display label and inspect original project-link targets before navigating. Use browser network tools or `curl -sSI '<link-from-page>'` for a public link. An old-slug URL fails even if it redirects correctly.
2. **Backstage (SC-003):** Confirm ingestion and TechDocs publication under the new key. Dispatch a current `main` TechDocs run if needed and have the catalog owner reconcile stale registrations without editing historical relationships. Search both names; require exactly one current component, the correct System → Domain, a working repository link, and published Docs.
3. **Slack (SC-004/005):** Use the new app installation and ensure the Slack workflow targets the new app ID per `docs/handbook/08-slack-app.md`. Before sign-off, record §3 readiness and confirm the exact installed event URL and Slack verification status; complete the URL challenge if prompted. As an existing workspace user, ask “What is your name?” Check the app and bot labels and the reply's self-identification. Compare installed scopes, event types, and access with the baseline. If apply ran early and the app cannot verify its URL or deliver a reply, keep acceptance blocked. Fix the new deployment and retry apply or the failed verification/delivery check as appropriate, without widening access or falling back to the deleted deployment.
4. **GitHub apps (SC-002/004):** Inspect the newly installed apps for all inventoried roles. Verify labels, roles, permissions, repository access, and direct project-link targets against the baseline and contract. New IDs are expected. Do not generate commits, PRs, issue edits, or other app activity for evidence.

Record pass, fail, or blocked for each surface and the deployment readiness check, with sanitized evidence. Require zero active stale references, zero old-name project redirects, exactly one current Backstage component, and matching baseline roles, permissions, and access. Rerun affected checks after fixes; for receiver or Slack changes, recheck §3 and Slack URL verification and delivery before signing off.
