"""The ways out of the sandbox: a port of this machine for each socket the agent listens on."""

import shutil
import socket
import tempfile
import threading

import pytest

from attempt import forward


@pytest.fixture
def path():
    """A short path: a Unix socket's is limited to about a hundred characters."""
    folder = tempfile.mkdtemp(prefix="fw", dir="/tmp")
    yield f"{folder}/s"
    shutil.rmtree(folder)


def test_a_connection_is_passed_on_as_it_is_in_both_directions(path):
    agent = socket.socket(socket.AF_UNIX)
    agent.bind(path)
    agent.listen()
    seen = []

    def serve():
        for _ in range(2):
            connection, _ = agent.accept()
            with connection:
                said = b""
                while piece := connection.recv(4096):
                    said += piece
                seen.append(len(said))
                connection.sendall(b"heard " + said[-5:])

    threading.Thread(target=serve, daemon=True).start()
    port = forward.listen(path)
    for said in (b"hello", b"x" * 300_000 + b"-last"):
        with socket.create_connection(("127.0.0.1", port), 5) as here:
            here.sendall(said)
            here.shutdown(socket.SHUT_WR)
            heard = b""
            while piece := here.recv(4096):
                heard += piece
        assert heard == b"heard " + said[-5:]
    assert seen == [5, 300_005]
    agent.close()


def test_a_port_is_only_on_this_machine_and_closes_when_nobody_listens_behind_it(path):
    port = forward.listen(path)
    with socket.create_connection(("127.0.0.1", port), 5) as here:
        here.settimeout(5)
        assert here.recv(1) == b""


def test_one_that_takes_no_more_does_not_cost_the_other_its_answer():
    """As when a server refuses a long upload: it says why, and stops listening."""
    (client, one), (other, server) = socket.socketpair(), socket.socketpair()
    server.close()
    client.sendall(b"more than it wants")
    forward.copy(one, other)
    one.sendall(b"too long")  # what the other direction still has to pass on
    assert client.recv(100) == b"too long"
    for held in (client, one, other):
        held.close()
