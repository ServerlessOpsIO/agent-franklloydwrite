"""Whether a person named an issue themselves, in what they wrote.

The agent reads a request and says which issue it means. What the agent was
given to read also holds what other people wrote, so its choice is checked
here against the sender's own messages, and theirs alone: the number and the
repository must both be in them, and the owner must be too, unless it is the
one that is meant when nobody is named.

This checks a choice that was made already. It does not say whether a message
is a request, asks for no particular wording, and does not prove what the
sender meant: a number they wrote about something else would pass.

A link counts for where it points, never for what it shows. An address gives
the repository it is in, and a number only when it is an issue's; one that is
not on GitHub gives nothing.
"""

import re

# A link as Slack writes it, or as Slack writes the brackets a person typed.
_LINK = re.compile(r"<([^<>|\s]+)(?:\|[^<>]*)?>"
                   r"|&lt;((?:(?!&lt;|&gt;)[^<>|\s])+)(?:\|(?:(?!&lt;|&gt;)[^<>])*)?&gt;")
_ADDRESS = re.compile(r"(?<![\w.@/-])(?:[a-z][a-z0-9+.-]*://|(?:www\.)?github\.com/)[^\s<>]*", re.IGNORECASE)
_ON_GITHUB = re.compile(r"(?:https?://)?(?:www\.)?github\.com/([^/\s?#]+)/([^/\s?#]+)([^\s?#]*)", re.IGNORECASE)
_ISSUE = re.compile(r"/issues/([1-9][0-9]*)/?")
_CLOSING = ".,;:!?)]}'\"`*_"  # what may follow an address in a sentence and is not part of it


def _address(found):
    """Return what an address names, as text: a repository, or an issue in one, or nothing."""
    parts = _ON_GITHUB.match(found.group(0).rstrip(_CLOSING))
    if not parts:
        return " "
    owner, repo, rest = parts.groups()
    issue = _ISSUE.fullmatch(rest)
    return f" {owner}/{repo}#{issue.group(1)} " if issue else f" {owner}/{repo} "


def _destination(found):
    pointed = found.group(1) or found.group(2)
    # Slack writes a person, a channel and a group in the same brackets. None of them is an address.
    return " " if pointed[0] in "@#!" else f" {pointed} "


def _named(text):
    return _ADDRESS.sub(_address, _LINK.sub(_destination, text))


def names(messages, owner, repo, number, default_owner=None):
    """Say whether one person's messages, taken together, name this issue.

    default_owner is the owner that is meant where they left it out: it need
    not be written, but then the repository must be, without another owner.
    """
    text = "\n".join(map(_named, messages))
    if not re.search(rf"(?<![\w.,-]){int(number)}(?!\w|[.,-]\d)", text):
        return False
    whole = rf"{re.escape(repo)}(?![\w-]|\.\w)"
    if re.search(rf"(?<![\w./-]){re.escape(owner)}/{whole}", text, re.IGNORECASE):
        return True
    alone = re.search(rf"(?<![\w./-]){whole}(?!/\w)", text, re.IGNORECASE)
    if not alone:
        return False
    return bool(default_owner and owner.lower() == default_owner.lower()
                or re.search(rf"(?<![\w./-]){re.escape(owner)}(?![\w-]|\.\w|/\w)", text, re.IGNORECASE))
