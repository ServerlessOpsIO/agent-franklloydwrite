# Validation: AgentCore Direct Implementation

Evidence for [tasks.md](tasks.md). It holds counts, versions, IDs and outcomes only: no credential, repository content or message text.

## Status

| Gate | State |
|---|---|
| Local regression | Passed. See [Local suites](#local-suites-t030-t032) |
| RT-1 Isolation in deployed AgentCore | **Open.** Shown on local Linux arm64 only |
| RT-2 The fixture's real skill in all three modes | **Open.** Needs staging |
| RT-3 Lifetime, storage, concurrency, takeover | **Open.** Needs staging |
| RT-4 Scoped service access and Slack outcomes | **Open.** Needs staging |

Rollout stays off while any runtime gate is open.

## Baseline (T001)

Taken on 2026-12-24 at `f5b590a`, before any change of this feature.

| What | Result |
|---|---|
| Python | 3.14.7 |
| AWS SAM CLI | 1.172.1 |
| Unit suite | 2094 passed, 5 skipped |
| `sam validate --lint` | Valid |
| Failures that were there before | None |

## Isolation prototype (T003, local part)

Run on 2026-12-24 in a disposable Linux arm64 virtual machine (kernel 7.2), in a container from the agent's base image, as an ordinary user. The mechanism is Bubblewrap 0.12.0 (`bwrap`), from the base image's Debian packages.

A trusted parent process held synthetic markers in its environment, in a file, and in a file it left open. It also served a port on loopback and an abstract Unix socket. A child in the sandbox looked for each of them.

| Looked for from inside | Result |
|---|---|
| The parent's environment | Not there: only what the sandbox sets |
| The parent's and other processes | Not there: the child sees its own process namespace |
| The parent's open file | Not inherited |
| Another workspace, and the agent's own folder | Not there |
| The metadata address `169.254.169.254` | No route |
| The agent's port on loopback, and its abstract socket | Refused |
| Writing outside the workspace | `/usr` is read-only |
| Capabilities, and gaining any | None, and none can be gained |
| Making a further user namespace | Refused with `--disable-userns`. Since 2026-12-27 by a system-call filter instead: see below |

What the container must allow:

| Container setting | Outcome |
|---|---|
| User namespaces for an ordinary user | Needed |
| `/proc` not masked by the container runtime | Needed: with a masked `/proc` the kernel refuses the sandbox its own |
| Privileged container, or added capabilities | Not needed |

**Looked at in AgentCore Runtime on 2026-12-27**, after the first live run stopped at `isolation` / `not_available`. AWS documents none of this.

| In the deployed container, as the agent's user | Outcome |
|---|---|
| User, process and network namespaces | Can be made |
| A process table of the sandbox's own | Can be mounted |
| `/proc/sys` | Read-only, so `--disable-userns` fails: `bwrap: cannot open /proc/sys/user/max_user_namespaces: Read-only file system`. This alone stopped the run |

So the sandbox no longer uses `--disable-userns`. A seccomp filter refuses `clone` and `unshare` with a new user namespace, and says `clone3`, whose flags it cannot see, does not exist. The preflight still looks for `nesting` from inside. With `/proc/sys` read-only on Linux x86-64, the old sandbox failed with those same words and the new one held.

**The new sandbox was then tried in the same deployed container**, from a temporary folder, on Linux arm64 with Python 3.14.11. The preflight held, with all 12 facts as they must be. Threads, `git` and the Claude Agent SDK's own program started inside it, and its folder was removed.

**Not proven.** A whole implementation attempt has not yet run in AgentCore Runtime.

Any process in the runtime can ask the metadata address for the runtime role's credentials, whatever the network mode is. So the sandbox has no network of its own. Ordinary outbound access goes through a proxy in the trusted process, which refuses private, loopback and link-local addresses.

## Isolation of the integrated build (local)

Run on 2026-12-24 in the same virtual machine, with `/proc` unmasked and no added capabilities.

| What | Result |
|---|---|
| The preflight check, in the base image and in the agent's own image as built from `src/agent/Dockerfile` | Holds. All 12 facts it looks for are as they must be |
| The same check with the network, the environment or the user-namespace limit left open, or the agent's folder shared | Fails, and names what is open |
| The same check with `/proc` masked | The run stops at `isolation` / `not_available`. Nothing is run |
| A whole attempt with the Claude Agent SDK's own program, against a stand-in for the model and GitHub | Three commits published. The model's key was added outside the sandbox only |
| From inside: HTTPS and HTTP to a public address, through the proxy | Work |
| From inside: a direct connection, `169.254.169.254`, and the agent's port on loopback | Refused |
| Processes left after the sandbox ends | None |
| The agent's image, unpacked | 777 MB. AgentCore's limit is 2 GB |

The image was built before the last changes to the workflow's own code. The sandbox, the attempt and the image's packages have not changed since.

## Local suites (T030, T032)

Run on 2026-12-24 on macOS arm64 with the locked packages, and on Linux arm64 where a test needs a real sandbox.

| What | Result |
|---|---|
| Whole unit suite | 2417 passed, 9 skipped. Four of the skipped ones need Linux, and passed there. The other five have no cases, as at the baseline |
| The same, in one process and in CI's order | 2405 passed, 9 skipped, some commits earlier. The tests added since are in the count above |
| The tests that need Linux and Bubblewrap | Passed on Linux: 75 of the sandbox and its ways out, 50 of the attempt, 14 of the executor |
| `sam validate --lint` | Valid |
| Ordinary conversations and publishing documents | Their tests are in the suite, and pass unchanged |

These use stand-ins for GitHub, Slack, the model and time. What they show for each acceptance gate of the [contract](contracts/direct-implementation.md):

| Gate | Shown by |
|---|---|
| One request, one pull request, ready in both places, in order, nothing merged | `test_whole_way.py` |
| Admission: issue, person, repository, Plan, resume | `test_route.py`, `test_entry_contract.py`, `test_start_scenarios.py` |
| One guarded commit for each task group, and nothing repeated | `test_delivery_contract.py`, `test_delivery_replay.py` |
| An attempt that is gone is reconciled and not restarted | `test_takeover.py` |
| Readiness only with checks and milestones confirmed | `test_checks_contract.py` |
| Corrections, and who may ask for one | `test_review_contract.py` |
| Notices: retries, uncertainty, withdrawal and renewal | `test_notice_contract.py`, `test_notice_ledger.py`, `test_slack_implementation_notices.py` |
| The wake-up is the schedule's and carries nothing | `test_wakeup_contract.py` |
| A queued run is begun at once, and by the schedule if that is lost | `test_nudge.py`, `test_whole_way.py` |
| No runner, broker or grant for one in the template | `test_infrastructure.py` |

### Found and fixed on the way

- A correction that wrote every file as it was made an empty commit, and took readiness back.
- A failing check could be corrected on a pull request that had been closed meanwhile.
- Readiness posted on the issue just before a worker was lost was not taken back by a correction that came next.
- An earlier commit's ready comment could be taken for a corrected commit's, if the issue could not be read for a while.
- The attempt's tests, in a folder of their own, kept CI from importing six other test files.

## Staging fixture and evidence checklist (T002)

Nothing here has been prepared yet.

- [ ] Disposable repository, on the approved list of the test stack only
- [ ] Slack-connected test stack with the feature on
- [ ] Mapped requester, authorized reviewer, unauthorized commenter
- [ ] Required check that can be held, failed and passed by hand
- [ ] Two-task spec with a finished Plan and the real `/speckit-implement`
- [ ] Synthetic markers outside the attempt, and an owned HTTPS endpoint
