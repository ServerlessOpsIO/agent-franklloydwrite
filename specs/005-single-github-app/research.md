# Research: Single GitHub App

**Date**: 2026-12-25 | **Feature**: [spec.md](spec.md)

Findings are based on the checked-in SAM template, Python clients, manifests, tests, and rollout documentation. They do not establish the state of a live installation.

## 1. Deployment inputs and conditions (FR-001, FR-003, FR-004)

- **Decision:** Extract the existing two non-empty shared input checks into a condition named `GitHubAppConfigured`. Use it for existing publishing credential wiring and as one conjunct of `ImplementSpecs`. Keep `GitHubAppKeyStore` at its existing logical ID, with the same `NoEcho` input, base64 format, and `SecretString` binding. Remove the two implementation-only parameters and their key-store resource. Keep the existing CI variable/secret mappings and default-off behavior.
- **Rationale:** `template.yaml` uses the same client ID pattern and empty defaults for both pairs. The existing `PublishToGitHub` condition tests only the two shared credentials; giving that predicate a neutral name lets both paths use it without depending on each other's workflow settings. `cfn-parameters.json` already maps only the shared pair and does not opt CI stacks into spec implementation.
- **Alternatives considered:** Repeat both checks in each condition (can drift); keep two secret resources with the same value (duplicate storage and IAM); accept retired aliases (explicitly out of scope).

## 2. Runtime credential wiring and AWS boundary (FR-002, FR-004)

- **Decision:** Reuse `GITHUB_APP_CLIENT_ID` and `GITHUB_APP_KEY_SECRET_ARN` as the only runtime pair in the agent and both coordinator Lambda configurations (`FollowSpecImplementationFunction` and `ServeSpecRunnerFunction`). Let `ImplementationApp` inherit the existing credential resolution in `common.github.app.App`, preserving explicit injection for tests. Grant `GetSecretValue` on the shared secret only to the agent and those existing coordinator roles when their resources are enabled. Keep the ingress secret separate and do not change the Fargate task, runner execution/task roles, job payloads, or network.
- **Rationale:** Both coordinator functions are packaged from the same handler directory and today's template binds the implementation pair to both. The agent currently receives both pairs; one resolves all its App-backed calls. Retargeting existing grants preserves the credential boundary without expanding runner capabilities. Keeping IAM grants restricted to a single ARN also preserves the rotation path.
- **Alternatives considered:** Keep separate environment names pointing to the same pair (unnecessary wiring); share credentials with the runner (violates isolation); restructure the coordinator roles or authentication library (unrelated to consolidation).

## 3. Registration versus tokens (FR-002, FR-006)

- **Decision:** Keep `apps/github/manifest.json` as the default for `scripts/github_app_setup.py` and set its defaults to the union of the current token profiles. Remove `apps/github/implementation-manifest.json`. Keep document publishing, conversational read-only, and coordinator write scopes exactly as they are, including explicit single-repository narrowing when minting installation tokens. Keep anonymous public reading anonymous.
- **Rationale:** The current implementation write profile already contains the union. The manifest controls what GitHub can grant to the App; the token request controls what each consumer receives. Editing a manifest will not update an existing App; the operator must update its settings and approve installation permission changes as needed.
- **Alternatives considered:** Keep two manifests (unsupported second registration path); allow tokens to inherit the full registration grants (breaks least privilege); use public reads as fallback when authenticated implementation reads are denied (changes denial and authorization semantics).

## 4. Runtime failures, identity and cutover (FR-002, FR-004, FR-005)

- **Decision:** Keep existing route, identity, transport, delivery and correction logic. Use the bot identity returned for the shared App wherever the existing flow compares ownership or bot mentions. Retain the existing read/write denial paths. Document installation only on approved repositories for the intended workflows, keeping the independent implementation allowlist. No open-run migration, dual-read period, or App deletion in GitHub.
- **Rationale:** The implementation transport derives the bot from its connection rather than needing a second hard-coded name; the owner confirmed the separate App was never set up. An installation or permission denial is an action failure, not authorization to switch Apps or proceed.
- **Alternatives considered:** Map old bot names or migrate recorded branch ownership (no existing implementation runs); loosen allowlists, permissions or guards to make a staging check pass (contradicts spec).

## 5. Acceptance and rollout evidence (SC-001–SC-003)

- **Decision:** Use tag-aware infrastructure assertions with a condition truth table, fake-GitHub token request assertions for each profile using one configured pair, and the existing workflow regression suites. For feature acceptance run one App-backed document publication and one authorized implementation through ready-for-review on the same approved staging repository; verify the App actor against both. Preserve the existing implementation rollout gate and prerequisites, with the shared App substituted for old registration instructions. Failure and correction cases for this consolidation are automated, not extra feature-specific live runs.
- **Rationale:** `test_infrastructure.py` currently checks condition references and runner isolation; `test_github_app_setup.py`, `test_github_transport.py` and `test_route.py` cover manifest or token scopes and need assertions that distinguish these layers. A live successful run is still needed to prove GitHub actually grants the expected access and reports the same identity. The earlier implementation validation notes record its live rollout gate as not run.
- **Alternatives considered:** Trust only template string matching (does not prove each missing input disables the workflow); trust only staging success (misses denial and weaker-token regressions); waive the prior rollout gate (not authorized by the specification).
