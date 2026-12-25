# Contract: Shared GitHub App configuration and access

This changes deployment configuration and App identity, not Slack syntax or public HTTP APIs. The [issue request contract](../../004-github-issue-link-handling/contracts/slack-work-request.md) and the unaffected parts of the [implementation contract](../../002-speckit-implementation/contracts/sdd-implement.md) still apply.

## Deployment interface

| Input | Source in the existing CI mapping | Contract |
|---|---|---|
| `GitHubAppClientId` | Repository variable `X_GITHUB_APP_CLIENT_ID` | Shared client ID; empty by default; existing pattern and length limits retained. |
| `GitHubAppPrivateKey` | Repository secret `X_GITHUB_APP_PRIVATE_KEY_B64` | Corresponding private key, base64 on one line; empty by default; `NoEcho`, stored only via the shared Secrets Manager resource. Never output or log the value. |

`SpecImplementationAppClientId` and `SpecImplementationAppPrivateKey` are not accepted parameters. Remove them from any parameter overrides before deploying. No aliases, fallback lookup, or duplicate App key store.

| Shared input state | `SpecImplementationEnabled`, repository list and runner tag | Expected result |
|---|---|---|
| Both non-empty | Explicit `true`, non-empty list and tag | Shared App configured; implementation resources and routing enabled, subject to unchanged runtime authorization. |
| Both non-empty | Default/explicit `false`, or list empty, or tag empty (vary independently) | Shared App configured; implementation resources and routing off. |
| Client ID empty (key present) | Otherwise ready | Shared App not configured; implementation off. |
| Private key empty (ID present) | Otherwise ready | Shared App not configured; implementation off. |
| Both empty | Otherwise ready | Shared App not configured; implementation off. |

Configuration presence does not validate live credentials or installation. The agent and the enabled coordinator functions (including the broker-side Lambda, not the task) receive `GITHUB_APP_CLIENT_ID` and `GITHUB_APP_KEY_SECRET_ARN`. Their access is scoped to the shared `GitHubAppKeyStore` for this key. Neither the Fargate runner nor unrelated functions receive the App credentials or permission to read that store. Existing Slack/ingress conditions are unchanged.

## GitHub registration and runtime token contract

The one supported manifest is `apps/github/manifest.json`, used by the existing setup CLI. Keep the existing App name, private registration, inactive webhook, and no events. “—” means the permission is not requested; “read” and “write” are explicit requested levels.

| Repository permission | Manifest default | Document publishing token | Conversational implementation read token | Implementation coordinator token |
|---|---|---|---|---|
| `contents` | write | write | read | write |
| `pull_requests` | write | write | read | write |
| `issues` | write | — | read | write |
| `checks` | read | — | read | read |
| `statuses` | read | — | read | read |
| `metadata` | read | read | read | read |
| All others (including `workflows`) | — | — | — | — |

Request tokens explicitly for the one target repository; do not inherit the installation's full permissions or reuse a broader token for a narrower operation. The shared App must be installed only on selected repositories approved for at least one intended workflow. The existing publishing rules and separate implementation allowlist, signed requester mapping, confirmation, path, and branch checks still apply. Public repository reading already done anonymously stays anonymous.

**Expected denials:** Publishing retains its current failure outcomes and does not publish on refusal. Implementation keeps the existing non-disclosing issue-open refusal for an inaccessible issue; a denied required downstream action follows the existing refusal, blocker or retry behavior for that step. Denied reads do not imply absence of a rule or authorize a write. Neither flow switches Apps, widens scopes, or bypasses guards. Implementation continues to use the authenticated App bot identity for existing ownership and review-mention checks; no hard-coded retired App actor.
