"""One attempt at posting a notice, and what is known afterwards."""

import json
import socket
import ssl
from email.message import Message

import pytest

from common.slack import implementation_notices as slack
from common.spec_implementation.notices import DELIVERED, UNCERTAIN, UNDELIVERED, Outcome

TOKEN = b"xoxb-the-token"


class Slack:
    """A connection to Slack that is made, asked once, and answers with one thing."""

    def __init__(self, status=200, body=None, headers=None, fails=None, unreachable=None):
        self.status, self.raw, self.fails, self.unreachable = status, body, fails, unreachable
        self.headers, self.asked, self.closed = Message(), [], 0
        for name, value in (headers or {}).items():
            self.headers[name] = value

    def __call__(self):
        if self.unreachable:
            raise self.unreachable
        return self

    def request(self, method, path, body, headers):
        self.asked.append((method, path, json.loads(body), headers))
        if self.fails == "request":
            raise BrokenPipeError("SECRET")

    def getresponse(self):
        if isinstance(self.fails, Exception):
            raise self.fails
        return self

    def read(self, _):
        return self.raw if isinstance(self.raw, bytes) else json.dumps(self.raw).encode()

    def close(self):
        self.closed += 1


def post(connection, thread="111.222"):
    return slack.post("C1", thread, "**Ready**", connection, TOKEN)


def test_a_message_slack_has_is_delivered_with_its_place():
    connection = Slack(body={"ok": True, "channel": "C1", "ts": "111.333", "message": {"text": "Ready"}})
    assert post(connection) == Outcome(DELIVERED, receipt={"channel": "C1", "ts": "111.333"})
    [(method, path, said, headers)] = connection.asked
    assert (method, path) == ("POST", "/api/chat.postMessage")
    assert said == {"channel": "C1", "thread_ts": "111.222", "markdown_text": "**Ready**"}
    assert headers["Authorization"] == "Bearer xoxb-the-token" and connection.closed == 1


def test_without_a_thread_it_is_posted_in_the_conversation():
    connection = Slack(body={"ok": True, "channel": "D1", "ts": "1.2"})
    post(connection, thread=None)
    assert "thread_ts" not in connection.asked[0][2]


@pytest.mark.parametrize("reason", ["channel_not_found", "not_in_channel", "is_archived", "invalid_auth",
                                    "missing_scope", "msg_too_long"])
def test_a_known_refusal_proves_it_was_not_delivered(reason):
    connection = Slack(body={"ok": False, "error": reason})
    assert post(connection) == Outcome(UNDELIVERED, reason) and len(connection.asked) == 1


@pytest.mark.parametrize("wait, kept", [("30", 30), ("999999999", slack.MOST_WAIT), ("soon", None), (None, None)])
def test_being_told_to_wait_is_a_refusal_with_its_time(wait, kept):
    connection = Slack(429, b"", {"Retry-After": wait} if wait else {})
    assert post(connection) == Outcome(UNDELIVERED, "rate_limited", retry_after=kept)
    assert len(connection.asked) == 1  # and is not tried again here


@pytest.mark.parametrize("error", [socket.gaierror("SECRET"), ConnectionRefusedError("SECRET"),
                                   ssl.SSLCertVerificationError("SECRET"), socket.timeout("SECRET")])
def test_slack_that_was_never_reached_does_not_have_it(error):
    assert post(Slack(unreachable=error)) == Outcome(UNDELIVERED, "not_reached")


@pytest.mark.parametrize("connection", [
    Slack(fails="request"), Slack(fails=socket.timeout("SECRET")), Slack(fails=ConnectionResetError("SECRET")),
    Slack(500, {"ok": False, "error": "channel_not_found"}), Slack(503, b"<html>"), Slack(200, b""), Slack(200, b"[]"),
    Slack(200, {"ok": False, "error": "internal_error"}), Slack(200, {"ok": False, "error": "fatal_error"}),
    Slack(200, {"ok": False, "error": "a_new_one"}), Slack(200, {"ok": False}), Slack(200, {"ok": True}),
    Slack(302, b"elsewhere"),
], ids=lambda connection: f"{connection.status}-{connection.fails or connection.raw}"[:40])
def test_anything_else_is_uncertain_and_is_asked_once(connection):
    outcome = post(connection)
    assert outcome.state == UNCERTAIN and outcome.receipt is None and len(connection.asked) == 1
    assert "SECRET" not in str(outcome) and connection.closed == 1


def test_without_a_token_or_a_place_nothing_is_sent(monkeypatch):
    connection = Slack(body={"ok": True})
    monkeypatch.setattr(slack.identity, "secret", lambda **asked: None)
    assert slack.post("C1", None, "x", connection) == Outcome(UNDELIVERED, "no_token")
    assert slack.post(None, None, "x", connection, TOKEN) == Outcome(UNDELIVERED, "no_place")
    assert connection.asked == []


def test_the_token_is_the_deployment_s_slack_secret(monkeypatch):
    asked = []
    monkeypatch.setattr(slack.identity, "secret", lambda **named: asked.append(named) or TOKEN)
    slack.post("C1", None, "x", Slack(body={"ok": True, "channel": "C1", "ts": "1.2"}))
    assert asked == [{"name": "SLACK_BOT_TOKEN_SECRET_ARN"}]
