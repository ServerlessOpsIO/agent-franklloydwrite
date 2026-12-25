# Validation: AgentCore Direct Implementation

Evidence for [tasks.md](tasks.md). It holds counts, versions, IDs and outcomes only: no credential, repository content or message text.

## Status

| Gate | State |
|---|---|
| Local regression | See [Local suites](#local-suites) |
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
| Making a further user namespace | Refused with `--disable-userns` |

What the container must allow:

| Container setting | Outcome |
|---|---|
| User namespaces for an ordinary user | Needed |
| `/proc` not masked by the container runtime | Needed: with a masked `/proc` the kernel refuses the sandbox its own |
| Privileged container, or added capabilities | Not needed |

**Not proven.** AWS does not document whether AgentCore Runtime allows user namespaces or masks `/proc`. If either is missing, `bwrap` does not start, every attempt is stopped by the preflight, and direct implementation cannot be used there. Only the staging run can tell.

Any process in the runtime can ask the metadata address for the runtime role's credentials, whatever the network mode is. So the sandbox has no network of its own. Ordinary outbound access goes through a proxy in the trusted process, which refuses private, loopback and link-local addresses.

## Staging fixture and evidence checklist (T002)

Nothing here has been prepared yet.

- [ ] Disposable repository, on the approved list of the test stack only
- [ ] Slack-connected test stack with the feature on
- [ ] Mapped requester, authorized reviewer, unauthorized commenter
- [ ] Required check that can be held, failed and passed by hand
- [ ] Two-task spec with a finished Plan and the real `/speckit-implement`
- [ ] Synthetic markers outside the attempt, and an owned HTTPS endpoint
