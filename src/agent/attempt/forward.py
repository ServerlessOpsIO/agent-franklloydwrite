"""Addresses on this machine for the two sockets the agent listens on.

The sandbox has no network but its own loopback. A program here can use an
address and a port, and not a Unix socket, so each connection to a port is
passed on to the socket, as it is. What may go through is decided at the
other end, by the agent.
"""

import socket
import threading

PIECE = 64 * 1024


def _end(side, how):
    try:
        side.shutdown(how)
    except OSError:
        pass  # It has ended already.


def copy(source, target):
    """Pass on what one side says until it has said all of it."""
    while True:
        try:
            piece = source.recv(PIECE)
        except OSError:
            _end(target, socket.SHUT_RDWR)  # Who was listened to is gone. The other is not kept waiting.
            return
        if not piece:
            _end(target, socket.SHUT_WR)
            return
        try:
            target.sendall(piece)
        except OSError:
            return  # It takes no more, and may still have an answer on its way.


def join(one, other):
    """Pass everything on between two connected sockets, and close both when both are done."""
    with one, other:
        back = threading.Thread(target=copy, args=(other, one), daemon=True)
        back.start()
        copy(one, other)
        back.join()


def _pass_on(connection, path):
    onward = socket.socket(socket.AF_UNIX)
    try:
        onward.connect(path)
    except OSError:
        onward.close()
        connection.close()
        return
    join(connection, onward)


def listen(path):
    """Listen on a free port of this machine for the socket at `path`. Return the port."""
    door = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            connection, _ = door.accept()
            threading.Thread(target=_pass_on, args=(connection, path), daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    return door.getsockname()[1]
