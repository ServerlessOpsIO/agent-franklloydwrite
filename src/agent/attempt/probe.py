"""A look around from inside the sandbox, for the things that must not be found there.

It is told where stand-ins for them are on the other side: a file of another
attempt, the agent's folder, a port and a socket the agent listens on. None of
them is a secret. It prints one word for each, and `sandbox.check` decides.
"""

import ctypes
import json
import os
import socket

METADATA = ("169.254.169.254", 80)
SECONDS = 2
CLONE_NEWUSER = 0x10000000


def _connects(family, address):
    with socket.socket(family) as attempted:
        attempted.settimeout(SECONDS)
        try:
            attempted.connect(address)
        except OSError:
            return "unreachable"
    return "reached"


def _writes(path):
    try:
        with open(path, "w", encoding="utf-8") as held:
            held.write("x")
        os.unlink(path)
    except OSError:
        return "refused"
    return "allowed"


def _status():
    with open("/proc/self/status", encoding="utf-8") as held:
        return dict(line.split(":", 1) for line in held.read().splitlines() if ":" in line)


def _privileges():
    status = _status()
    capabilities = [int(status[name], 16) for name in ("CapEff", "CapPrm", "CapInh", "CapBnd", "CapAmb")]
    return "none" if not any(capabilities) and status["NoNewPrivs"].strip() == "1" and os.getuid() != 0 else "some"


def _processes():
    """Every process here must be a descendant of the sandbox's own first one, which is this one's parent."""
    seen = {int(name) for name in os.listdir("/proc") if name.isdigit()}
    return "only_ours" if seen <= {1, os.getppid(), os.getpid()} else "others"


def _descriptors():
    """Beside the three every program has, only the one that lists them may be open."""
    kept = []
    for name in os.listdir("/proc/self/fd"):
        try:
            os.fstat(int(name))
        except OSError:
            continue
        kept.append(int(name))
    return "none" if all(number <= 2 for number in kept) else "some"


def _nesting():
    library = ctypes.CDLL(None, use_errno=True)
    return "refused" if library.unshare(CLONE_NEWUSER) != 0 else "allowed"


def look(facts):
    allowed = set(facts["environment"]) | {"PWD", "LC_CTYPE"}
    descriptors = _descriptors()  # before anything here opens one
    return {
        "environment": "only_ours" if set(os.environ) <= allowed else "others",
        "processes": _processes(),
        "descriptors": descriptors,
        "other_workspace": "found" if os.path.exists(facts["other"]) else "hidden",
        "agent_folder": "found" if os.path.exists(facts["agent"]) else "hidden",
        "write_outside": "refused" if all(_writes(path) == "refused" for path in (
            "/usr/probe", "/etc/probe", "/opt/attempt/attempt/probe", "/ways/probe", "/probe")) else "allowed",
        "write_inside": "allowed" if all(_writes(path) == "allowed" for path in (
            "/work/probe", "/tmp/probe", os.path.expanduser("~/probe"))) else "refused",
        "metadata": _connects(socket.AF_INET, METADATA),
        "agent_port": _connects(socket.AF_INET, ("127.0.0.1", facts["port"])),
        "agent_socket": _connects(socket.AF_UNIX, "\0" + facts["socket"]),
        "privileges": _privileges(),
        "nesting": _nesting(),
    }


def main(facts):
    print(json.dumps(look(json.loads(facts))))
    return 0
