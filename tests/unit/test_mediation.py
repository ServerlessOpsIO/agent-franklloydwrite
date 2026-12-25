"""What a repository's commands may reach from their sandbox, and what they are told when they may not."""

import gzip
import http.client
import io
import json
import shutil
import socket
import tempfile
import threading
from email.message import Message
from pathlib import Path

import pytest

import mediation

MODEL, KEY = "claude-test-model", "sk-the-real-key"
PUBLIC = "93.184.215.14"


@pytest.fixture
def place():
    folder = tempfile.mkdtemp(prefix="md-", dir="/tmp")  # short: a Unix socket's path must be
    yield Path(folder) / "socket"
    shutil.rmtree(folder)


def connect(path):
    connection = socket.socket(socket.AF_UNIX)
    connection.settimeout(5)
    connection.connect(str(path))
    return connection


def everything(connection):
    held = b""
    while piece := connection.recv(65536):
        held += piece
    return held


# --- outbound ---------------------------------------------------------------------


@pytest.fixture
def echo():
    """A server that answers with all it was told, once it was told all of it."""
    listening = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            try:
                connection, _ = listening.accept()
            except OSError:
                return
            with connection:
                connection.sendall(b"heard:" + everything(connection))
    threading.Thread(target=serve, daemon=True).start()
    yield listening.getsockname()[1]
    listening.close()


@pytest.fixture
def outbound(place, echo):
    dialed = []

    def dial(address, port):
        dialed.append((address, port))
        return socket.create_connection(("127.0.0.1", echo))
    names = {"example.com": [PUBLIC], "both.test": [PUBLIC, "10.0.0.1"], "metadata.test": ["169.254.169.254"],
             "nothing.test": []}

    def look_up(host, port):
        if host in names:
            return names[host]
        if host.endswith(".test"):
            raise socket.gaierror("no such name")
        return [host]
    proxy = mediation.Outbound(place, look_up, dial)
    proxy.dialed = dialed
    yield proxy
    proxy.close()


def say(path, text):
    with connect(path) as connection:
        connection.sendall(text)
        try:
            connection.shutdown(socket.SHUT_WR)
        except OSError:
            pass  # It was answered and let go of before all of it was said.
        return everything(connection)


def test_a_tunnel_goes_to_the_address_that_was_looked_at(outbound, place):
    answer = say(place, b"CONNECT example.com:443 HTTP/1.1\r\nHost: example.com:443\r\n\r\nhello")
    assert answer == b"HTTP/1.1 200 Connection Established\r\n\r\nheard:hello"
    assert outbound.dialed == [(PUBLIC, 443)]  # the address, and not the name again


def test_a_plain_request_is_passed_on_to_its_own_place(outbound, place):
    answer = say(place, b"POST http://example.com/a?b=c HTTP/1.1\r\nHost: example.com\r\nProxy-Connection: keep-alive"
                        b"\r\nProxy-Authorization: x\r\nContent-Length: 4\r\n\r\nbody")
    assert answer == (b"heard:POST /a?b=c HTTP/1.1\r\nHost: example.com\r\nContent-Length: 4\r\n"
                      b"Connection: close\r\n\r\nbody")
    assert outbound.dialed == [(PUBLIC, 80)]


@pytest.mark.parametrize("target", [
    "169.254.169.254:80", "metadata.test:80", "127.0.0.1:8080", "[::1]:8080", "10.0.0.1:443", "192.168.1.1:80",
    "both.test:443", "nothing.test:443", "[fd00:ec2::254]:80", "[::ffff:169.254.169.254]:80",
    "[64:ff9b::a9fe:a9fe]:80", "[2002:a9fe:a9fe::]:80", "0.0.0.0:80", "224.0.0.1:80", "100.64.0.1:80",
])
def test_nothing_that_is_not_public_is_reached(outbound, place, target):
    assert say(place, f"CONNECT {target} HTTP/1.1\r\n\r\n".encode()).startswith(b"HTTP/1.1 403 ")
    assert say(place, f"GET http://{target}/latest/meta-data HTTP/1.1\r\n\r\n".encode()).startswith(b"HTTP/1.1 403 ")
    assert outbound.dialed == []


@pytest.mark.parametrize("said", [
    b"nonsense\r\n\r\n", b"CONNECT example.com HTTP/1.1\r\n\r\n", b"CONNECT example.com:x HTTP/1.1\r\n\r\n",
    b"GET /only-a-path HTTP/1.1\r\n\r\n", b"GET ftp://example.com/ HTTP/1.1\r\n\r\n",
    b"GET http://user:word@example.com/ HTTP/1.1\r\n\r\n", b"CONNECT example.com:443", b"",
    b"GET http://example.com/ HTTP/1.1\r\nX: " + b"x" * mediation.HEAD_BYTES + b"\r\n\r\n",
])
def test_what_is_not_a_request_goes_nowhere(outbound, place, said):
    assert say(place, said).startswith(b"HTTP/1.1 400 ") and outbound.dialed == []


def test_a_name_there_is_not_is_said_to_be_out_of_reach(outbound, place):
    assert say(place, b"CONNECT missing.test:443 HTTP/1.1\r\n\r\n").startswith(b"HTTP/1.1 502 ")


def test_this_machine_is_not_reached_by_another_of_its_addresses(echo):
    with pytest.raises(mediation.Refused):
        mediation.dial("127.0.0.1", echo)


def test_every_connection_ends_with_the_attempt(outbound, place):
    with connect(place) as connection:
        connection.sendall(b"CONNECT example.com:443 HTTP/1.1\r\n\r\n")
        assert connection.recv(100).startswith(b"HTTP/1.1 200 ")
        outbound.close()
        everything(connection)  # comes to an end
    with pytest.raises(OSError):
        connect(place)


# --- the model --------------------------------------------------------------------


class Answer:
    def __init__(self, status, content_type, pieces, **headers):
        self.status, self.pieces, self.headers = status, list(pieces), Message()
        for name, value in {"Content-Type": content_type, **headers}.items():
            self.headers[name.replace("_", "-")] = value

    def read1(self, _):
        piece = self.pieces.pop(0) if self.pieces else b""
        if isinstance(piece, Exception):
            raise piece
        return piece


@pytest.fixture
def relay(place):
    class Relay(mediation.Model):
        sent, held = [], KEY
        answer = Answer(200, "text/event-stream", [b"event: a\n\n", b"event: message_stop\n\n"], X_Internal="x")

    def call(path, headers, body):
        served.sent.append((path, headers, json.loads(body)))
        if isinstance(served.answer, Exception):
            raise served.answer
        return served.answer, io.BytesIO()
    Relay.sent = []
    served = Relay(place, MODEL, lambda: served.held, call)
    yield served
    served.close()


def ask(path, model=MODEL, route="/v1/messages?beta=true", method="POST", body=None, headers=None):
    connection = http.client.HTTPConnection("model")
    connection.sock = connect(path)
    said = json.dumps({"model": model, "messages": [{"role": "user", "content": "SOURCE"}]}) if body is None else body
    connection.request(method, route, said, {
        "x-api-key": "the-key-is-not-here", "anthropic-version": "2023-06-01", "anthropic-beta": "a-beta",
        "X-Forwarded-For": "10.0.0.1", **(headers or {})})
    answer = connection.getresponse()
    return answer.status, dict(answer.getheaders()), answer.read()


def test_a_call_is_passed_on_with_the_key_the_sandbox_never_had(relay, place):
    status, headers, body = ask(place)
    [(path, sent, asked)] = relay.sent
    assert path == "/v1/messages?beta=true" and asked["model"] == MODEL
    assert sent == {"x-api-key": KEY, "content-type": "application/json", "anthropic-version": "2023-06-01",
                    "anthropic-beta": "a-beta"}
    assert (status, body) == (200, b"event: a\n\nevent: message_stop\n\n")
    assert headers["Content-Type"] == "text/event-stream" and "X-Internal" not in headers
    assert KEY not in str(headers)


@pytest.mark.parametrize("asked, status, reason", [
    ({"model": "another-model"}, 403, "model_not_allowed"),
    ({"route": "/v1/files"}, 404, "not_found"),
    ({"route": "/v1/messages/../files"}, 404, "not_found"),
    ({"route": "/v1/messages?x=y"}, 404, "not_found"),
    ({"route": "http://elsewhere.test/v1/messages"}, 404, "not_found"),
    ({"method": "GET"}, 404, "not_found"),
    ({"method": "DELETE"}, 404, "not_found"),
    ({"body": "not json"}, 400, "bad_request"),
    ({"body": "[]"}, 400, "bad_request"),
    ({"headers": {"Content-Length": str(mediation.MODEL_BYTES + 1)}, "body": ""}, 413, "too_large"),
    ({"headers": {"Transfer-Encoding": "chunked"}, "body": ""}, 411, "length_required"),
])
def test_only_a_session_s_calls_and_only_this_deployment_s_model(relay, place, asked, status, reason):
    answered = ask(place, **asked)
    assert (answered[0], json.loads(answered[2])) == (status, {"error": reason}) and relay.sent == []


def test_a_packed_call_is_read_and_sent_plain(relay, place):
    """The SDK's program packs its longer calls."""
    packed = {"Content-Encoding": "gzip"}
    assert ask(place, body=gzip.compress(json.dumps({"model": MODEL, "messages": []}).encode()), headers=packed)[0] == 200
    [(_, sent, asked)] = relay.sent
    assert asked == {"model": MODEL, "messages": []} and "content-encoding" not in sent
    assert ask(place, body=gzip.compress(b'{"model": "another-model"}'), headers=packed)[0] == 403
    assert ask(place, body=b"not packed", headers=packed)[0] == 400
    assert ask(place, body=gzip.compress(b'{"model": "m"}')[:-9], headers=packed)[0] == 400
    assert ask(place, headers={"Content-Encoding": "br"})[0] == 400
    assert len(relay.sent) == 1


def test_a_packed_call_is_not_unpacked_beyond_its_limit(relay, place, monkeypatch):
    monkeypatch.setattr(mediation, "MODEL_BYTES", 10_000)
    assert ask(place, body=gzip.compress(b" " * 5_000_000), headers={"Content-Encoding": "gzip"})[0] == 413


def test_the_model_that_is_checked_is_the_model_that_is_sent(relay, place):
    ask(place, body='{"model": "another-model", "model": "%s"}' % MODEL)
    assert relay.sent[0][2] == {"model": MODEL}


def test_a_call_that_fails_says_so_without_its_error(relay, place):
    relay.answer = RuntimeError(f"the request: SOURCE {KEY}")
    status, _, body = ask(place)
    assert status == 502 and json.loads(body) == {"error": "model_unavailable"}
    relay.held = None
    assert ask(place)[0] == 503


def test_the_model_s_own_refusal_is_passed_on_so_that_it_can_be_waited_for(relay, place):
    relay.answer = Answer(429, "application/json", [b'{"type":"error"}'], Retry_After="7")
    status, headers, body = ask(place)
    assert (status, headers["Retry-After"], body) == (429, "7", b'{"type":"error"}')


def test_an_answer_that_breaks_off_does_not_look_whole(relay, place):
    relay.answer = Answer(200, "text/event-stream", [b"event: a\n\n", ConnectionResetError()])
    with pytest.raises(http.client.IncompleteRead):
        ask(place)


def test_the_key_goes_to_one_place(monkeypatch):
    made = []

    class Connection:
        def __init__(self, host, timeout):
            made.append(host)

        def request(self, method, path, body, headers):
            made.append((method, path))

        def getresponse(self):
            return Answer(302, "text/plain", [], Location="https://elsewhere.test/")
    monkeypatch.setattr(mediation.http.client, "HTTPSConnection", Connection)
    monkeypatch.setenv("HTTPS_PROXY", "http://elsewhere.test")
    answer, _ = mediation.call_model("/v1/messages", {}, b"{}")
    assert answer.status == 302 and made == ["api.anthropic.com", ("POST", "/v1/messages")]
