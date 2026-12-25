# Data Model: Single GitHub App

No new application records, tables, or runtime migrations. The changed data is deploy-time configuration and the identity behind existing repository handles.

| Entity | Fields | Relationships and validation |
|---|---|---|
| Shared GitHub App | Client ID; App bot identity as returned by GitHub; registration permissions | One existing App backs both authenticated workflows. Registration defaults come from `apps/github/manifest.json`; live settings and installation approval control actual grants. Anonymous public reads do not use this App. |
| Shared credential pair | `GitHubAppClientId` (non-secret, empty by default, existing `^[A-Za-z0-9._-]{0,64}$` pattern); `GitHubAppPrivateKey` (confidential base64 key on one line, empty by default, `NoEcho`) | Both must be non-empty to provision `GitHubAppKeyStore`. That secret's value comes only from the shared key parameter. The agent and enabled coordinator functions receive only the client ID and secret reference, not the key in their environment. No retired input or fallback. |
| Repository installation and token | Installation identity; selected repository; token permission profile; expiry | Installation and required grants must cover the target. Each token is requested for one repository with the same workflow-specific bounds as before; see [contract](contracts/github-app.md#github-registration-and-runtime-token-contract). Installation does not replace configured repository or requester authorization. |
| Implementation configuration and run (unchanged) | Enable flag, approved repositories, runner tag, principal map, protected paths; existing recorded target IDs, progress and checkpoints | Deployment gating still requires explicit opt-in, approved repository configuration and runner tag. The signed, mapped requester and target allowlist are checked as before; empty principal mapping authorizes nobody. Run records and transitions do not change. Runner payloads, roles and persisted state do not carry GitHub App credentials. |

## Configuration and action transitions

1. **Incomplete pair** (either field empty): no shared key store or App environment pair; App-backed publishing does not enable and spec implementation remains off. Anonymous reads are unaffected.
2. **Complete pair, implementation prerequisites not all present**: shared secret and agent App configuration exist; no spec implementation resources or routing. App-backed publishing remains subject to its existing runtime rules.
3. **Complete pair plus implementation prerequisites**: implementation resources are provisioned; only authorized, in-scope requests may start work. A missing installation or permission fails the affected action through its existing denial handling; it does not change the deployment state or trigger fallback.
4. **Rotate the shared key**: update the existing shared secret input and redeploy, preserving the client ID and secret logical resource. Verify both configured workflows before retiring the old key. Removing either credential disables both authenticated paths on redeploy. To disable only implementation, turn off its flag instead.

No transition from an old implementation App run is defined: the separate App was never set up. Removing the retired inputs requires deployment callers to stop sending them, not any stored-data conversion.
