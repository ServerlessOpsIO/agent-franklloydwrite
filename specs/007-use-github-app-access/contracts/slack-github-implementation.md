# Contract: Slack-to-GitHub Spec Implementation

**Interface**: Existing Slack message, GitHub issue comment and pull request; existing CloudFormation controls. No new public endpoint, command, or GitHub credential.

## Request and authorization

- In an eligible conversation in the connected workspace, use `sdd-implement https://github.com/OWNER/REPO/issues/N` or `Please work on OWNER/REPO#N`. Existing Slack link markup and parser rules still apply. A spec path alone is not a new request target, and zero or multiple distinct issue references receive existing guidance before GitHub lookup.
- `SpecImplementationEnabled` and existing App setup are still required. Verified workspace membership is sufficient to ask, not to skip issue, Plan, execution, or publication checks. Legacy `SpecImplementationPrincipals` and `SpecImplementationRepositories` are deprecated no-ops, whether absent, empty, stale or contradictory. Verification failures do not start work. Service calls, unsigned text, prompt history and untrusted attachments cannot substitute for verified Slack input.
- Any owner/repository targeted by a valid request is evaluated through the configured App's installation on that repository and its applicable permissions. No public-issue credential, document publisher, personal token, other installation or broader scope as fallback. The same name under different owners is never the same target.
- Existing explicit Plan and resume confirmations remain tied to the original verified Slack principal where required, with existing commands, evidence and current revision. Slack identity gives no GitHub correction authority. A GitHub correction must follow existing role/reviewer rules or an already verified GitHub requester-ID match on that run. Claims of being the Slack requester do not count.

## Observable outcomes

| Condition | Slack | GitHub / execution |
|---|---|---|
| Issue cannot be opened under App access | Generic could-not-open / no work started; do not distinguish an inaccessible private issue from a nonexistent issue. Existing temporary guidance allowed for a GitHub-declared transient failure. | No further issue/spec probing, mutation or launch for that request. |
| Existing check stops admission or requires consent | Existing guidance, refusal or consent prompt; no start notice. | Existing behavior, including no launch while blocked or waiting. |
| Eligible request is durably queued | Immediate acknowledgment in the original conversation, explicitly pending issue-side confirmation. After issue confirmation, a start notice there may say work is queued; it does not claim the command ran. | Agent records and confirms the start comment on the related issue before beginning implementation. Replays follow existing journal and duplicate handling. |
| Start comment rejected or cannot be confirmed | Blocker, with confirmed progress only; no Slack claim that work started. | No attempt launch or publication. Existing allowable pre-launch artifacts and journal handling remain. |
| Issue start comment confirmed; Slack start notice uncertain or retries exhausted | Record the notice outcome without claiming delivery; do not resend an uncertain post. | Continue implementation and allow normal completion under existing safeguards. The run may succeed without passing acceptance if the Slack start notice is not observed. |
| Required access or permission fails later | Blocked step with sanitized reason and already confirmed progress only; no completion or readiness claim for the blocked work. | Stop at that step; no alternate credentials, privilege broadening, or undo of earlier confirmed changes. |
| Fresh run completes successfully | Existing progress and follow-up delivery rules; the start signal and ready follow-up use the originating conversation. | Both the issue start comment and exactly one open, unmerged App-authored implementation PR for the issue are observable. Existing readiness and repository safety checks still gate publication/readiness as applicable. |

Slack transport retains its distinction between confirmed delivery, definitive rejection and uncertain delivery. A failed or uncertain notice is not evidence a person saw it; do not repeatedly resend an ambiguous post. For acceptance, require actual observation of both start surfaces and the one PR, rather than inferring delivery from state alone.
