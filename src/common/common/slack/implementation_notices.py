"""One attempt at posting a message for the spec implementation workflow.

The other calls to Slack (`api`) try again by themselves and say only whether
it worked. For telling a requester that their work is ready, or is no longer,
that is not enough: a message that Slack took without the answer arriving
must not be posted a second time. So here there is exactly one request, made
without a library that might repeat it, and what is known afterwards is said
as it is (`notices.Outcome`):

- Slack answered that it has the message, with its place: delivered;
- the connection was never made, or Slack answered with a refusal that is
  known to be one: certainly not delivered;
- anything else, a timeout and an answer that is not understood included:
  uncertain.

Nothing here logs. Slack's own words are not passed on, only fixed ones.
"""

import http.client
import json

from common.spec_implementation import identity
from common.spec_implementation.notices import DELIVERED, UNCERTAIN, UNDELIVERED, Outcome

ENV_TOKEN = "SLACK_BOT_TOKEN_SECRET_ARN"
HOST = "slack.com"
PATH = "/api/chat.postMessage"
SECONDS = 10
MOST_WAIT = 24 * 60 * 60
ANSWER_BYTES = 256 * 1024

# Answers that say the message was not posted. One that is not listed proves nothing.
REFUSALS = frozenset((
    "access_denied", "account_inactive", "as_user_not_supported", "cannot_reply_to_message", "channel_not_found",
    "ekm_access_denied", "invalid_arguments", "invalid_auth", "is_archived", "is_inactive", "message_limit_exceeded",
    "messages_tab_disabled", "missing_scope", "msg_too_long", "no_permission", "no_text", "not_allowed_token_type",
    "not_authed", "not_in_channel", "org_login_required", "rate_limited", "ratelimited", "restricted_action",
    "restricted_action_non_threadable_channel", "restricted_action_read_only_channel",
    "restricted_action_thread_locked", "restricted_action_thread_only_channel", "team_access_not_granted",
    "token_expired", "token_revoked", "user_not_in_channel",
))


def _wait(headers):
    """Return the seconds Slack asked to be left alone for, or None."""
    value = (headers.get("Retry-After") or "").strip()
    return min(int(value), MOST_WAIT) if value.isascii() and value.isdigit() else None


def _read(status, headers, body):
    """Return what an answer proves."""
    wait = _wait(headers)
    if status == 429:
        return Outcome(UNDELIVERED, "rate_limited", retry_after=wait)
    try:
        said = json.loads(body)
    except ValueError:
        said = None
    if not isinstance(said, dict) or status >= 500:
        return Outcome(UNCERTAIN, "no_answer")
    if said.get("ok") is True:
        if isinstance(said.get("ts"), str) and isinstance(said.get("channel"), str):
            return Outcome(DELIVERED, receipt={"channel": said["channel"], "ts": said["ts"]})
        return Outcome(UNCERTAIN, "no_receipt")
    error = said.get("error")
    if said.get("ok") is False and isinstance(error, str) and error in REFUSALS:
        return Outcome(UNDELIVERED, error, retry_after=wait)
    return Outcome(UNCERTAIN, "unknown_answer")


def _connect():
    connection = http.client.HTTPSConnection(HOST, timeout=SECONDS)
    connection.connect()
    return connection


def post(channel, thread, text, connect=_connect, token=None):
    """Post Markdown text in a conversation, or in a thread of it, once. Return the Outcome."""
    if not isinstance(channel, str) or not channel:
        return Outcome(UNDELIVERED, "no_place")
    token = token or identity.secret(name=ENV_TOKEN)
    if not token:
        return Outcome(UNDELIVERED, "no_token")
    said = {"channel": channel, "markdown_text": text, **({"thread_ts": thread} if thread else {})}
    try:
        connection = connect()
    except (OSError, http.client.HTTPException):
        return Outcome(UNDELIVERED, "not_reached")  # nothing was said yet
    # From here on Slack may have the message, whatever is heard of it.
    try:
        connection.request("POST", PATH, body=json.dumps(said).encode("utf-8"), headers={
            "Authorization": f"Bearer {token.decode('utf-8')}", "Content-Type": "application/json; charset=utf-8"})
        answer = connection.getresponse()
        return _read(answer.status, answer.headers, answer.read(ANSWER_BYTES))
    except Exception:  # pylint: disable=broad-except
        return Outcome(UNCERTAIN, "no_answer")  # its text can quote the message
    finally:
        connection.close()
