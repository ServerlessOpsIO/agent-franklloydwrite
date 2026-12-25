"""The two ways out of an attempt's sandbox, served by the agent.

The sandbox has no network (`sandbox`). What a repository's commands may reach
is offered to them on two Unix sockets in the attempt's folder:

- the model (`Model`): the calls a session with the model makes, for the model
  this deployment uses. The key is put in here. The sandbox never has it;
- everything else (`Outbound`): an ordinary HTTP proxy, so that tests can fetch
  packages and call public addresses. A name is looked up here, once, and the
  connection is made to the address that was looked at. An address that is not
  a public one is refused, and that is what keeps the machine's metadata
  address (which hands out the agent's AWS credentials), the agent's own port
  and the network around it out of reach.

Neither reads more of what passes than it needs to, and neither logs any of
it. Both end with the attempt: `close` ends every open connection too.
"""

import http.client
import ipaddress
import json
import socket
import threading
import zlib
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

from attempt.forward import PIECE, join

CONNECTIONS = 64            # at one time, for each of the two
HEAD_BYTES = 32 * 1024      # the longest request line and headers the proxy reads
HEAD_SECONDS = 30
DIAL_SECONDS = 20

MODEL_HOST = "api.anthropic.com"
MODEL_PATHS = ("/v1/messages", "/v1/messages/count_tokens")
MODEL_QUERIES = ("", "beta=true")
MODEL_BYTES = 32 * 1024 * 1024  # what the model's API itself takes in one call
MODEL_SECONDS = 10 * 60         # without a word from the model
MODEL_ANSWER_HEADERS = ("Content-Type", "Retry-After", "X-Should-Retry", "Request-Id")

NAT64 = ipaddress.ip_network("64:ff9b::/96")


class Refused(Exception):
    """This is not a place the sandbox may reach."""


class _Socket:
    """A Unix socket that serves each connection on a thread of its own, until it is closed."""

    def __init__(self, path):
        self._open, self._lock, self._closed = set(), threading.Lock(), False
        self._listening = socket.socket(socket.AF_UNIX)
        self._listening.bind(str(path))
        self._listening.listen(CONNECTIONS)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                connection, _ = self._listening.accept()
            except OSError:
                return
            if not self._keep(connection):
                connection.close()
                continue
            threading.Thread(target=self._one, args=(connection,), daemon=True).start()

    def _keep(self, held):
        """Remember an open socket, so that closing this closes it. Return False when there is no room for it."""
        with self._lock:
            if self._closed or len(self._open) >= 2 * CONNECTIONS:
                return False
            self._open.add(held)
            return True

    def _one(self, connection):
        try:
            self.serve(connection)
        except (OSError, ValueError, http.client.HTTPException):
            pass  # The connection ends. What was wrong with it can quote it.
        finally:
            self._let_go(connection)

    def _let_go(self, held):
        with self._lock:
            self._open.discard(held)
        held.close()

    def serve(self, connection):
        raise NotImplementedError

    def close(self):
        with self._lock:
            self._closed, held = True, list(self._open)
        for one in (self._listening, *held):
            try:
                one.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self._listening.close()


# --- everything else ------------------------------------------------------------------


def public(address):
    """Say whether an address is a public one, also when it is written inside another."""
    try:
        held = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if held.version == 6:
        within = held.ipv4_mapped or held.sixtofour or (held.teredo or (None, None))[1]
        if within is None and held in NAT64:
            within = ipaddress.IPv4Address(int(held) & 0xFFFFFFFF)
        if within is not None and not public(str(within)):
            return False
    return held.is_global and not held.is_multicast


def look_up(host, port):
    """Return the addresses of a name."""
    return [found[4][0] for found in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def dial(address, port):
    """Connect to an address. Raises Refused when it turns out to be this machine itself."""
    connected = socket.create_connection((address, port), timeout=DIAL_SECONDS)
    if connected.getpeername()[0] == connected.getsockname()[0]:
        connected.close()
        raise Refused()
    connected.settimeout(None)
    return connected


def _place(text, default=None):
    """Return the host and port of `host:port`. Raises ValueError when it is not one."""
    split = urlsplit(f"//{text}")
    port = split.port or default
    if not split.hostname or not port or split.username is not None or split.path or split.query:
        raise ValueError("not a place")
    return split.hostname, port


class Outbound(_Socket):
    """An HTTP proxy to public addresses."""

    def __init__(self, path, look_up=look_up, dial=dial):  # pylint: disable=redefined-outer-name
        self.look_up, self.dial = look_up, dial
        super().__init__(path)

    def _reach(self, host, port):
        addresses = self.look_up(host, port)
        # One address that is not public is enough: a name that has both is not an ordinary one.
        if not addresses or not all(public(address) for address in addresses):
            raise Refused()
        failed = OSError()
        for address in addresses[:4]:
            try:
                return self.dial(address, port)
            except OSError as error:
                failed = error
        raise failed

    @staticmethod
    def _head(connection):
        """Return a request's line, its headers, and what came after them."""
        connection.settimeout(HEAD_SECONDS)
        held = b""
        while b"\r\n\r\n" not in held:
            piece = connection.recv(PIECE)
            if not piece or len(held) + len(piece) > HEAD_BYTES + PIECE:
                raise ValueError("no request")
            held += piece
        connection.settimeout(None)
        head, rest = held.split(b"\r\n\r\n", 1)
        if len(head) > HEAD_BYTES:
            raise ValueError("too long")
        line, *headers = head.decode("latin-1").split("\r\n")
        return line, headers, rest

    @staticmethod
    def _asked(line, headers, rest):
        """Return where a request goes, and what is said there first: nothing for a tunnel."""
        method, target, version = line.split(" ")
        if method == "CONNECT":
            return _place(target), rest, True
        split = urlsplit(target)
        if split.scheme != "http":
            raise ValueError("not a proxy request")
        path = (split.path or "/") + (f"?{split.query}" if split.query else "")
        # One request for each connection, so what follows is the body and goes to the same place.
        kept = [header for header in headers
                if header.split(":", 1)[0].strip().lower() not in ("connection", "proxy-connection",
                                                                   "proxy-authorization", "keep-alive")]
        said = "\r\n".join([f"{method} {path} {version}", *kept, "Connection: close"]) + "\r\n\r\n"
        return _place(split.netloc, 80), said.encode("latin-1") + rest, False

    def serve(self, connection):
        try:
            place, first, tunnel = self._asked(*self._head(connection))
        except ValueError:
            return self._say(connection, "400 Bad Request")
        try:
            onward = self._reach(*place)
        except Refused:
            return self._say(connection, "403 Forbidden")
        except (OSError, UnicodeError):
            return self._say(connection, "502 Bad Gateway")
        if not self._keep(onward):
            onward.close()
            return self._say(connection, "503 Service Unavailable")
        try:
            if tunnel:
                connection.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            onward.sendall(first)
            join(connection, onward)
        finally:
            self._let_go(onward)
        return None

    @staticmethod
    def _say(connection, status):
        connection.sendall(f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode("ascii"))


# --- the model ------------------------------------------------------------------------


def call_model(path, headers, body):
    """Make one call to the model's API. Return the answer, to be read as it arrives, and what to close after.

    No redirect is followed and no proxy is used: the key goes to one place.
    """
    connection = http.client.HTTPSConnection(MODEL_HOST, timeout=MODEL_SECONDS)
    try:
        connection.request("POST", path, body=body, headers=headers)
        return connection.getresponse(), connection
    except BaseException:
        connection.close()
        raise


class _Call(BaseHTTPRequestHandler):
    """One call from the sandbox to the model."""

    protocol_version = "HTTP/1.1"
    timeout = HEAD_SECONDS

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        pass

    def version_string(self):
        return "agent"

    def _refuse(self, status, reason):
        body = json.dumps({"error": reason}).encode("ascii")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        """Return what came with the call, or None when it was refused. It is read before anything else is
        refused: a caller that is still sending when the connection ends does not see the answer."""
        length = self.headers.get("Content-Length") or ("" if self.command == "POST" else "0")
        if not length.isascii() or not length.isdigit() or self.headers.get("Transfer-Encoding"):
            self._refuse(411, "length_required")
        elif int(length) > MODEL_BYTES:
            self._refuse(413, "too_large")
        else:
            body = self.rfile.read(int(length))
            if len(body) == int(length):
                return self._unpacked(body)
            self._refuse(400, "bad_request")
        return None

    def _unpacked(self, body):
        """Return the body as it was before it was packed, or None when the call was refused."""
        packing = (self.headers.get("Content-Encoding") or "identity").strip().lower()
        if packing == "identity":
            return body
        unpacking, plain = zlib.decompressobj(zlib.MAX_WBITS | 16), None
        if packing == "gzip":
            try:
                plain = unpacking.decompress(body, MODEL_BYTES + 1)  # and no more, however much there is
            except zlib.error:
                pass
        if plain is None or (len(plain) <= MODEL_BYTES and not unpacking.eof):
            self._refuse(400, "bad_request")
            return None
        if len(plain) > MODEL_BYTES:
            self._refuse(413, "too_large")
            return None
        return plain

    def _other(self):
        if self._body() is not None:
            self._refuse(404, "not_found")

    do_GET = do_HEAD = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _other

    def do_POST(self):  # pylint: disable=invalid-name
        body = self._body()
        if body is None:
            return None
        path, _, query = self.path.partition("?")
        if path not in MODEL_PATHS or query not in MODEL_QUERIES:
            return self._refuse(404, "not_found")
        try:
            asked = json.loads(body)
        except ValueError:
            asked = None
        if not isinstance(asked, dict):
            return self._refuse(400, "bad_request")
        if asked.get("model") != self.server.model:
            return self._refuse(403, "model_not_allowed")
        key = self.server.key()
        if not key:
            return self._refuse(503, "model_unavailable")
        # What is sent is what was read here, and not the sandbox's words, in which a name may appear twice.
        sent = {"x-api-key": key, "content-type": "application/json",
                "anthropic-version": self.headers.get("anthropic-version") or "2023-06-01"}
        if self.headers.get("anthropic-beta"):
            sent["anthropic-beta"] = self.headers["anthropic-beta"]
        try:
            answer, held = self.server.call(self.path, sent, json.dumps(asked).encode("utf-8"))
        except Exception:  # pylint: disable=broad-except
            return self._refuse(502, "model_unavailable")  # An error here can quote the request.
        try:
            return self._pass_on(answer)
        finally:
            held.close()

    def _pass_on(self, answer):
        """Pass the answer on as it arrives. One that breaks off here breaks off there too."""
        self.connection.settimeout(MODEL_SECONDS)
        self.send_response(answer.status)
        for name in MODEL_ANSWER_HEADERS:
            if answer.headers.get(name):
                self.send_header(name, answer.headers[name])
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()
        while piece := answer.read1(PIECE):
            self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
        self.wfile.write(b"0\r\n\r\n")


class Model(_Socket):
    """The model's API, for one model and the calls a session makes. `key()` returns the key or None."""

    def __init__(self, path, model, key, call=call_model):
        self.model, self.key, self.call = model, key, call
        super().__init__(path)

    def serve(self, connection):
        _Call(connection, ("sandbox", 0), self)
