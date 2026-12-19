"""Slack messages that carry more than what their writer wrote, for tests (spec 004, FR-009).

Each is the `event` of a Slack Events API message, as Slack sends one for:

- a preview: Slack unfurled a link and attached what it found there;
- an attachment: a file sent with the message;
- a forward: someone else's message, forwarded with a comment;
- a share: a message shared from another channel, with a comment.

In each, the writer's own words are the event's `text` and nothing else. The
rest names another issue (`IGNORED_URL`, `IGNORED_REFERENCE`) in every place
Slack has for it, so that a test can tell whether any of it was read.
"""

KINDS = ("preview", "attachment", "forward", "share")

IGNORED_URL = "https://github.com/ExampleOrg/shop/issues/99"
IGNORED_REFERENCE = "ExampleOrg/shop#99"
# In everything here that the writer did not write, and nowhere else.
MARKER = "issues/99"
ELSEWHERE = "Please work on <{url}|{ref}> NOT-THE-WRITERS-WORDS".format(url=IGNORED_URL, ref=IGNORED_REFERENCE)


def _rich_text(text):
    """The writer's own words as Slack also sends them, in blocks."""
    return [{"type": "rich_text", "block_id": "b1", "elements": [
        {"type": "rich_text_section", "elements": [{"type": "text", "text": text}]}]}]


def _preview():
    # A page the writer linked to, whose text Slack fetched. What the page says is not theirs.
    page = "https://example.com/planning-notes"
    return {"attachments": [{
        "id": 1, "service_name": "Example", "service_icon": "https://example.com/favicon.ico",
        "from_url": page, "original_url": page, "title_link": page,
        "title": f"Planning notes: {IGNORED_REFERENCE}",
        "text": ELSEWHERE, "fallback": f"Example: {ELSEWHERE}"}]}


def _attachment():
    return {"subtype": "file_share", "upload": True, "files": [{
        "id": "F0123FILE", "name": "issues-99.md", "title": IGNORED_REFERENCE, "filetype": "markdown",
        "mimetype": "text/markdown", "url_private": "https://files.slack.com/files-pri/T0-F0/issues/99.md",
        "permalink": "https://example.slack.com/files/U0/F0/issues/99.md",
        "preview": ELSEWHERE, "plain_text": ELSEWHERE}]}


def _quoted(footer=None):
    quoted = {
        "is_msg_unfurl": True, "is_share": True, "author_id": "U0SOMEONE", "author_name": "Someone Else",
        "channel_id": "C0ELSEWHERE", "channel_team": "T0123ABCD", "ts": "1731780000.000100",
        "from_url": "https://example.slack.com/archives/C0ELSEWHERE/p1731780000000100",
        "original_url": "https://example.slack.com/archives/C0ELSEWHERE/p1731780000000100",
        "text": ELSEWHERE, "fallback": f"[November 16th, 2026 10:00 AM] someone: {ELSEWHERE}",
        "message_blocks": [{"team": "T0123ABCD", "channel": "C0ELSEWHERE", "ts": "1731780000.000100",
                            "message": {"blocks": _rich_text(ELSEWHERE)}}],
        "mrkdwn_in": ["text"]}
    if footer:
        quoted["footer"] = footer
    return quoted


def _forward():
    return {"attachments": [_quoted()]}


def _share():
    return {"attachments": [_quoted(footer="Posted in #elsewhere"), _preview()["attachments"][0]]}


_MAKERS = {"preview": _preview, "attachment": _attachment, "forward": _forward, "share": _share}


def event(kind, text):
    """Return the fields of a message event of one kind, written with `text`."""
    return {"text": text, "blocks": _rich_text(text), **_MAKERS[kind]()}
