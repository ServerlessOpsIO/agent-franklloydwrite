# Validation: Single GitHub App

**Date**: 2026-12-24 | **Branch**: `feature/005-single-github-app` | **Guide**: [quickstart.md](quickstart.md)

**Summary**

- Local verification: **passed**.
- Staging acceptance (T016, the live part of SC-003): **not run**. See [Staging acceptance](#staging-acceptance).
- Spec implementation stays off by default. The existing rollout gate,
  [T032 of spec 002](../002-speckit-implementation/validation.md#staging-verification), is still open and
  still has to pass before it is turned on in production.

Local results use stand-ins for GitHub, Secrets Manager, ECS, the table and the runner. No live credential
was used in them.

## Test runs

Python 3.14.7, the committed `Pipfile.lock`, SAM CLI 1.172.1. The baseline is `main` at `4b767b7`. The
results after the change are for the working tree on top of that commit.

| Run | Result |
|---|---|
| Baseline, full unit suite | 2050 passed, 5 skipped |
| Baseline, `sam validate --lint` | valid |
| New assertions before the production change | 29 failed, each for the missing shared wiring, the retired inputs or the second manifest; every test of existing behaviour in the same files passed |
| `pipenv run github-app manifest` | Prints the one manifest, with the six permissions of the [contract](contracts/github-app.md) |
| After the change, full unit suite | 2094 passed, 5 skipped |
| After the change, `sam validate --lint` | valid |

- The full suite after the change was run as seven `pytest` processes side by side, which together cover
  all of `tests/unit`. The baseline was run that way and in one process, with the same result.
- The 5 skipped tests are the same ones as on `main`.
- A shell with `AWS_PROFILE` set to a profile that does not exist fails 51 tests, with or without this
  change. Unset it for the run.

## Success criteria

| Criterion | Local result | Evidence |
|---|---|---|
| SC-001: one App, one pair | Pass | `test_infrastructure.py`: the pair is the only App input, one store holds the key, and no retired name is left in the template. `test_github_app_setup.py`: one registration, the command's default. |
| SC-002: the credential checks hold for the shared pair | Pass | `test_infrastructure.py::test_each_missing_credential_and_each_gate_turns_off_what_it_should` works out the template's own conditions for every row of the contract's matrix, each missing credential on its own included. The defaults, the client ID's pattern and `NoEcho` are asserted. |
| SC-003: same App for both, live | **Not run** | See [Staging acceptance](#staging-acceptance). |
| SC-003: failure and correction regressions | Pass | The scenarios below. |

## Scenarios

| Scenario | Evidence |
|---|---|
| Both workflows use the shared App | Each is made as a deployment makes it, from the environment, with no App handed to it: `test_publishing.py`, `test_route.py`, `test_github_transport.py`. Each proof of identity GitHub was shown names the shared client ID, and the key was read from the shared secret. |
| Each token keeps its own limits | The three token requests are compared with permissions written out in the tests, for one repository each. Reading a public repository makes no use of the App (`test_repositories.py`). |
| The retired settings do nothing | `test_github_transport.py::test_the_retired_settings_are_no_app_at_all` |
| A denial is final | Not installed, token refused and action refused, for publishing, for a conversation and for the coordinator: the outcome is as before, no other App and no wider token is tried, and nothing goes on past the refused step. |
| Who and where are still limited | An empty or unmapped list, and a repository that is not approved, are refused before the App is used at all (`test_route.py`). |
| Refused, failed and stale corrections | The existing suites pass unchanged. Added: a correction GitHub refuses to take is not published and not tried again (`test_checks_contract.py`). |

## The runner has no App credentials

- **Template**: only the agent and the two coordinator functions name the client ID or the key's secret. The
  runner's two roles, its task definition and the Slack functions do not (`test_infrastructure.py`).
- **What a job is started with**: the real call that starts a task gives the container the broker's address,
  the job's token and the model's name, and changes no role (`test_dispatcher.py`).

## Audit of names

The two retired parameters, their two environment variables, the second key store and the second manifest are
gone from the source, the template and the operator guidance. They are still named in the tests that prove
they are gone, in one note in `docs/handbook/03-configuration.md` that says to remove them from overrides,
and in the records of earlier specs, which are history and were not edited.

## Staging acceptance

**Not run.** T016 stays open in [tasks.md](tasks.md). What was looked at on 2026-12-24, without changing
anything:

| Needed | State |
|---|---|
| The App's permissions, granted and approved | **Ready.** The live installation of `franklloydwrite` has the manifest's six permissions exactly, and is not suspended. |
| The App on selected repositories only | **Not as the contract asks.** The installation covers all repositories of the organisation. |
| The shared client ID and key in the deployment's sources | Both names are present in this repository. Their values were not looked at. |
| A stack with the workflow on | None known. The stacks CI deploys have it off. Needs an authorised deployment with the staging parameters. |
| The runner image | CI does not build it. Not confirmed to be in the registry. |
| An approved, disposable repository with a typed issue, a merged Plan pull request, planned tasks, the `/specify-implement` command and a required check | Not chosen or prepared. |
| A signed, mapped requester | Not configured. |

To finish: settle the rows above, then follow sections 2 and 3 of the [quickstart](quickstart.md) and record
here the commit, the repository, the links to both pull requests and the issue, the App shown on each, the
checks' results and the ready-for-review notice, and that nothing was merged or written to the default
branch. The remaining evidence for T032 is collected separately.
