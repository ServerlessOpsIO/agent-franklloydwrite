# Quickstart: Validate GitHub Issue Link Handling

Run after implementation, from the repository root. See the [Slack assignment contract](contracts/slack-work-request.md) for exact input shapes and the [data model](data-model.md) for selection and start boundaries.

## 1. Set up and run local tests

Use Python 3.14 and Pipenv. Local tests use fake GitHub and Slack fixtures; no deployed credentials are needed.

```bash
pipenv install --dev
pipenv run pytest -vv tests/unit/spec_implementation tests/unit/handlers/ReceiveSlackEvent tests/unit/handlers/AnswerSlackMessage tests/unit/common/test_agentcore.py tests/unit/test_github_app.py
pipenv run test-unit
```

In addition to the existing workflow suite (pairing, authorization, consent, duplicate starts and runner gates), require these scenario assertions in the focused suites:

| Scenario | Evidence to check |
|---|---|
| Five FR-001 patterns, with the bare URL repeated in literal and entity angle wrappers | Signed agent route selects the intended issue and never selects the conflicting display URL/reference. Include an invalid destination with an issue-looking label; no fallback and no GitHub call. |
| Missing issue, spec-only (path and old `owner/repo:specs/name` syntax), mixed spec/issue | Missing/spec-only ask for issue input with zero calls or work starts; mixed input resolves only the selected issue, regardless of the supplied spec path. |
| Two distinct candidates, including one that the fake would refuse | Choose-one reply before any GitHub call, including approval/installation lookups; no created run, write or launch. |
| Single issue declines to open | Simulate HTTP 503 without `Retry-After`, 429 or rate-limit 403, and an explicit temporary setup response: suggest retry. Simulate 404, ordinary 403, a timeout with no response, malformed result and PR returned through `/issues/`: neutral failure, no existence claim or retry advice. In either group assert no run created, no write and no runner launch even after a scheduler tick. |
| URL normalization | Try slash, query and comment-fragment variants separately, then combined with a casing variant and shorthand for the same issue. Expect the same issue, no ambiguity. Reject extra path segments, double trailing slash, and lookalike hosts. |
| Source provenance | With each of preview, attachment, forward and share in representative Slack event fixtures, run an assignment with no issue in its authored body, then one with a different issue in its body. Confirm what travels as `origin.said`, then verify both outcomes at the signed route for each content type: zero work starts in the first case; only the authored issue is selected, with no choose-one reply, in the second. Separately check earlier context and prompt-only issues; an assertion without a signed body cannot start work from the prompt. |
| Log redaction | Use distinct markers in fixture Slack bodies and raw GitHub errors. Capture logs during Slack assignment handling, App setup failure, and issue GET failure; confirm the raw bodies, errors, and their markers are absent. |

## 2. Smoke-test the Slack entry point

Use an authorized test workspace/deployment with the existing implementation workflow enabled, a verified/mapped Slack requester, and a disposable approved repository where the App can read issues. Prepare accessible issues with native types and distinct explicitly paired specs on `main`, with valid plan evidence if verifying queueing. Use fresh issue/spec pairs (or a reset sandbox) for independent positive cases so existing-run handling does not obscure the results. A staging workflow can start work: use test specs only, not production work.

1. In a DM or an eligible channel mention, send a separate `Please work on …` message for each of the five contract patterns. Create linked display text with Slack's link editor and point it at a different test issue than the label. Inspect the reply and the test run's recorded issue or start comment. The intended issue must be selected on the first message in all five cases; the issue in the label must not be selected. Repeat the plain-URL case with literal and escaped wrappers in the event fixtures if Slack auto-normalizes typed brackets.
2. Try the pull-request destination with an issue-looking label, a spec-only path, no reference, and two distinct issues (one may be inaccessible). Expect issue guidance, or choose-one for the last case, and no new work. Resend without the second reference to verify that the workflow does not infer a selection from earlier messages.
3. Send one issue plus a different spec path. Verify the stored work target comes from the issue and its actual paired spec. Send the slash, query and comment-anchor forms separately and together in a fresh request; each identifies the same issue and the combined request is not ambiguous.
4. Use a share/forward with a work-request comment, first without an issue in the comment, then with a different authored issue; verify that only the comment can select work. Use local fixtures for preview/attachment cases or Slack encodings that cannot be produced directly in the test workspace. Use fake GitHub, not a live service outage, for failure wording and precise call ordering.

Record pass/fail for SC-001–SC-006 with sanitized evidence. For negative cases record the fixed outcome and zero starts; for positive cases record the selected fixture issue and whether queueing/consent matched the fixture. Report any unavailable live scenario as not run, not as a pass. Feature acceptance is correct selection and gating, not completion of the issue's implementation.
