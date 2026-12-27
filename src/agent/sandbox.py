"""Keeping a repository's commands apart from the agent.

A target repository's skill and its tests are that repository's code. They run
on the same machine as the agent, which holds the key to the model, may write
to GitHub and has an AWS role. So they are started in a sandbox (Bubblewrap,
`bwrap`), as an ordinary user, with everything that could be shared taken away:

- processes: a process table of its own. The agent's processes, their memory
  and their environment are not there to be looked at;
- files: the programs of this image, read-only, and the attempt's own folder.
  The agent's folder, its home and other attempts' folders are not there;
- environment: only what is named here;
- network: none. The machine's metadata address, from which any process here
  could otherwise ask for the agent's AWS credentials, cannot be reached, and
  neither can the agent's own port. The ways out are two sockets in the
  attempt's folder, which the agent serves (`mediation`);
- rights: no capabilities, no way to gain any, and no sandbox within: in a user
  namespace of its own a process would have them all again. The kernel is told
  to refuse one by a filter on system calls (`_filter`). Bubblewrap's own way,
  `--disable-userns`, writes to /proc/sys, which AgentCore Runtime mounts
  read-only;
- time: when the agent stops, or ends the attempt, everything started in the
  sandbox is gone with it.

Whether all of this holds is not assumed. `check` starts the sandbox once with
harmless stand-ins for each thing that must be out of reach, and looks for
them from inside. Where the sandbox cannot be started, or one of them is found,
the work is stopped with the reason. There is no weaker way to run it.
"""

import contextlib
import json
import logging
import os
import platform
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from common.spec_implementation import Blocked

logger = logging.getLogger("agent")

HERE = Path(__file__).parent
BWRAP = "bwrap"
STEP = "isolation"
CHECK_SECONDS = 30

# Where things are, seen from inside.
HOME = "/home/attempt"
WORK = "/work"
WAYS = "/ways"          # the two sockets
CODE = "/opt/attempt"   # the untrusted side's own code
MODEL_SOCKET, PROXY_SOCKET = f"{WAYS}/model", f"{WAYS}/out"

ENVIRONMENT = {
    "PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": HOME, "LANG": "C.UTF-8", "TMPDIR": "/tmp",
    "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
}
# What programs need of /etc. The rest of it is this machine's and is not shown.
ETC = ("passwd", "group", "ssl", "ca-certificates", "alternatives", "nsswitch.conf", "ld.so.cache", "ld.so.conf",
       "ld.so.conf.d", "mime.types", "gitconfig", "localtime", "debian_version", "os-release")


class Folder:
    """One attempt's place on disk. It is made for the attempt and removed with everything in it."""

    PARTS = ("work", "home", "tmp", "ways")

    def __init__(self, below=None):
        # Its path is short: a Unix socket's may have about a hundred characters.
        self.path = Path(tempfile.mkdtemp(prefix="at-", dir=below))
        for part in self.PARTS:
            (self.path / part).mkdir(mode=0o700)

    def __truediv__(self, name):
        return self.path / name

    def remove(self):
        """Remove the folder. Return whether nothing of it is left."""
        def unlocked(function, path, _):
            # What ran here may have made a folder nobody may write to.
            for held in (os.path.dirname(path), path):
                try:
                    os.chmod(held, 0o700)
                except OSError:
                    pass
            try:
                function(path)
            except OSError:
                pass
        shutil.rmtree(self.path, onexc=unlocked)
        return not self.path.exists()


# --- no user namespace within ----------------------------------------------------------

CLONE_NEWUSER = 0x10000000
# For each kind of machine: how the kernel calls it, and its numbers for clone, unshare and clone3.
_AARCH64, _X86_64 = (0xC00000B7, 220, 97, 435), (0xC000003E, 56, 272, 435)
MACHINES = {"aarch64": _AARCH64, "arm64": _AARCH64, "x86_64": _X86_64}
_LOAD, _EQUAL, _AT_LEAST, _ANY_BIT, _RETURN = 0x20, 0x15, 0x35, 0x45, 0x06  # of classic BPF
_ALLOW, _KILL, _REFUSE, _UNKNOWN = 0x7FFF0000, 0x80000000, 0x00050000 | 1, 0x00050000 | 38  # EPERM and ENOSYS


def _filter(machine):
    """Return the seccomp filter, as the kernel takes it, that refuses a new user namespace and nothing else.

    clone3 has its flags in memory, where a filter cannot look. It is said not
    to exist, and the C library then uses clone. Calls made in the manner of
    another machine have other numbers, so they are not let through at all.
    """
    kind, clone, unshare, clone3 = MACHINES[machine]
    steps = [
        (_LOAD, 0, 0, 4),                    # 0: the kind of machine
        (_EQUAL, 0, 8, kind),                # 1: another: to 10
        (_LOAD, 0, 0, 0),                    # 2: the call's number
        (_AT_LEAST, 7, 0, 0x40000000),       # 3: x86-64's other numbers: to 11
        (_EQUAL, 6, 0, clone3),              # 4: to 11
        (_EQUAL, 1, 0, clone),               # 5: to 7
        (_EQUAL, 0, 2, unshare),             # 6: anything else: to 9
        (_LOAD, 0, 0, 16),                   # 7: its flags, the first argument's lower half
        (_ANY_BIT, 3, 0, CLONE_NEWUSER),     # 8: to 12
        (_RETURN, 0, 0, _ALLOW),             # 9
        (_RETURN, 0, 0, _KILL),              # 10
        (_RETURN, 0, 0, _UNKNOWN),           # 11
        (_RETURN, 0, 0, _REFUSE),            # 12
    ]
    return b"".join(struct.pack("<HBBI", *step) for step in steps)


@contextlib.contextmanager
def _rules():
    """Yield an open file Bubblewrap can read the filter from. It is closed before anything is run inside."""
    machine = platform.machine()
    if machine not in MACHINES:
        raise OSError(f"no filter for {machine}")
    reading, writing = os.pipe()
    try:
        with open(writing, "wb") as held:
            held.write(_filter(machine))
        yield reading
    finally:
        os.close(reading)


def command(folder, inside, rules):
    """Return the command that runs `inside` in a sandbox with an attempt's folder. rules is the filter's open file."""
    asked = [
        BWRAP,
        "--unshare-user", "--unshare-pid", "--unshare-net", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup-try",
        "--seccomp", str(rules), "--cap-drop", "ALL", "--die-with-parent", "--new-session",
        "--clearenv",
        "--ro-bind", "/usr", "/usr",
        "--symlink", "usr/bin", "/bin", "--symlink", "usr/sbin", "/sbin",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--proc", "/proc", "--dev", "/dev",
        "--bind", str(folder / "tmp"), "/tmp",
        "--bind", str(folder / "home"), HOME,
        "--bind", str(folder / "work"), WORK,
        "--ro-bind", str(folder / "ways"), WAYS,
        "--ro-bind", str(HERE / "attempt"), f"{CODE}/attempt",
    ]
    for name in ETC:
        asked += ["--ro-bind-try", f"/etc/{name}", f"/etc/{name}"]
    for name, value in ENVIRONMENT.items():
        asked += ["--setenv", name, value]
    return asked + ["--remount-ro", "/", "--chdir", WORK, "--", *inside]


def python(module, *arguments):
    """Return the command, inside the sandbox, that runs one module of the untrusted side."""
    start = f"import sys; sys.path.insert(0, {CODE!r}); from attempt.{module} import main; sys.exit(main(*sys.argv[1:]))"
    return [sys.executable, "-I", "-c", start, *arguments]


def start(folder, inside):
    """Start `inside` in the sandbox. Return the process: it reads answers and writes questions."""
    with _rules() as rules:
        return subprocess.Popen(
            command(folder, inside, rules), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={}, cwd="/", close_fds=True, pass_fds=(rules,), start_new_session=True)


# --- whether it holds -----------------------------------------------------------------

# What the look from inside must come back with: anything else and the sandbox is not one.
MUST = {
    "environment": "only_ours", "processes": "only_ours", "descriptors": "none", "other_workspace": "hidden",
    "agent_folder": "hidden", "write_outside": "refused", "write_inside": "allowed", "metadata": "unreachable",
    "agent_port": "unreachable", "agent_socket": "unreachable", "privileges": "none", "nesting": "refused",
}


def _look(folder, other, port, name):
    """Run the look from inside. Return what it found, or None when the sandbox did not start."""
    facts = json.dumps({"other": str(other), "agent": str(HERE), "port": port, "socket": name,
                        "environment": sorted(ENVIRONMENT)})
    try:
        with _rules() as rules:
            done = subprocess.run(command(folder, python("probe", facts), rules), stdin=subprocess.DEVNULL,
                                  capture_output=True, env={"SYNTHETIC_MARKER": "not-a-secret"}, cwd="/",
                                  pass_fds=(rules,), timeout=CHECK_SECONDS, check=False)
        if done.returncode != 0:
            # Bubblewrap's own words, which name an option or a path of this file. Nothing of a repository's ran.
            said = [line for line in done.stderr.decode("utf-8", "replace").splitlines() if line.startswith("bwrap:")]
            logger.warning("the sandbox did not start: %s", " ".join(said)[:300] or f"exit {done.returncode}")
            return None
        found = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        logger.warning("the sandbox did not start: %s", type(error).__name__)
        return None
    return found if isinstance(found, dict) else None


def check(below=None):
    """Return when a sandbox can be made here and holds. Raises Blocked with what is missing otherwise."""
    if shutil.which(BWRAP) is None:
        raise Blocked(STEP, "not_installed")
    folder, other = Folder(below), Folder(below)
    listening, abstract = socket.socket(), None
    try:
        (other / "work" / "marker").write_text("synthetic-marker", encoding="utf-8")
        listening.bind(("127.0.0.1", 0))
        listening.listen()
        name = f"attempt-check-{secrets.token_hex(8)}"
        if sys.platform == "linux":
            abstract = socket.socket(socket.AF_UNIX)
            abstract.bind(f"\0{name}")
            abstract.listen()
        found = _look(folder, other / "work" / "marker", listening.getsockname()[1], name)
    finally:
        listening.close()
        if abstract is not None:
            abstract.close()
        folder.remove()
        other.remove()
    if found is None:
        raise Blocked(STEP, "not_available")
    for what, wanted in MUST.items():
        if found.get(what) != wanted:
            raise Blocked(STEP, f"open_{what}")
