# Data Model: GitHub Issue Link Handling

**Spec**: [GitHub Issue Link Handling](spec.md) | **External behavior**: [Slack assignment contract](contracts/slack-work-request.md)

These are transient logical records unless noted. No store, queue schema, or migration is added.

| Entity | Fields | Relationships and validation |
|---|---|---|
| Slack work request | Verified requester and reply context (existing); current authored body (`said`); recognized assignment introducer | One current message, zero or more presentation spans. Only authenticated body text after mention stripping is actionable. Excludes prompt text, earlier messages and structured preview, attachment and forwarded/shared content. A forwarded message's own text is not the forwarding user's commentary. |
| Reference span | Body span; representation (bare URL, Slack-wrapped URL, labeled Slack link, shorthand); destination for links, display text if present | A span maps to zero or one candidate. Consume the entire link so its label never yields a separate reference. Do not mine URL interiors, fragments, or repository spec paths for another reference. |
| Issue candidate | Owner, repository, positive integer issue number; canonical comparison key `(lower(owner), lower(repo), number)` | Multiple spans may map to the same key. One trailing slash, query and fragment do not affect identity. Only the accepted GitHub URL shape or unlinked shorthand can produce a candidate; a candidate is not yet proof of accessibility or issue type. |
| Issue-open result | Selected candidate; outcome (`opened`, `not_opened`, `temporarily_unavailable`) | Only after a unique candidate and authorization/approval. `opened` requires a readable non-PR issue object with a positive integer `id` and a positive integer `number` matching the selected candidate. A missing `id` is `not_opened`. Temporary requires an explicit GitHub response signal, not merely a missing response. No raw error payload in the reply or logs. |
| Resolved target and run (existing) | `RelatedIssue` (repository/issue IDs, number, URL, native/normalized type); paired `RepositorySpec` (repository ID, spec directory, pinned `main` SHA, related issue); `Run` | Accessible issue is the only new-work selector; pairing still requires explicit nonconflicting references. Existing persisted run key remains repository ID plus spec directory. Existing consent refers to that run/spec key, not to a new assignment form. |

## Selection and start transitions

1. In scope and verified → extract and canonicalize candidates locally. Out-of-scope conversation does not assign work; verification/permission refusals do not read GitHub.
2. Zero → request an issue input. More than one distinct key → ask the user to choose and resend a request naming one. Neither creates run or pending selection state, consults GitHub, or launches work.
3. One → apply repository approval, then read that issue if approved. A failed read returns the appropriate neutral/retry reply, with no run or downstream writes. No fallback target is chosen.
4. Opened → existing issue/spec pairing, evidence and ownership checks. An existing blocker may stop the request; otherwise follow the existing consent or queue path. Only the existing scheduled path may start the runner. A queued response is not proof of a start.
