"""The sandbox an attempt runs in: what it is made with, and that one that does not hold is not used.

The last part starts the real thing. It needs Linux and Bubblewrap that may
make namespaces, and is skipped where there is none, as on a Mac.
"""

import json
import os
import struct
import subprocess
import time

import pytest

import sandbox
from common.spec_implementation import Blocked
from real_sandbox import real

GOOD = dict(sandbox.MUST)


@pytest.fixture
def folder(tmp_path):
    made = sandbox.Folder(tmp_path)
    yield made
    made.remove()


@pytest.fixture
def installed(monkeypatch):
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: f"/usr/bin/{name}")


def pairs(asked, option, size=2):
    return [tuple(asked[at + 1:at + 1 + size]) for at, held in enumerate(asked) if held == option]


def test_nothing_is_shared_that_could_lead_back_to_the_agent(folder):
    asked = sandbox.command(folder, ["true"], 7)
    for option in ("--unshare-user", "--unshare-pid", "--unshare-net", "--unshare-ipc", "--clearenv",
                   "--die-with-parent", "--new-session"):
        assert option in asked, option
    assert pairs(asked, "--cap-drop", 1) == [("ALL",)] and "--cap-add" not in asked and "--share-net" not in asked
    assert pairs(asked, "--seccomp", 1) == [("7",)]
    assert "--disable-userns" not in asked  # it writes to /proc/sys, which is read-only in AgentCore Runtime
    # What may be written is the attempt's own, and no more.
    assert pairs(asked, "--bind") == [(str(folder / "tmp"), "/tmp"), (str(folder / "home"), sandbox.HOME),
                                      (str(folder / "work"), sandbox.WORK)]
    shown = [source for source, _ in pairs(asked, "--ro-bind")]
    assert shown == ["/usr", str(folder / "ways"), str(sandbox.HERE / "attempt")]  # of the agent, one folder
    assert all(source.startswith("/etc/") for source, _ in pairs(asked, "--ro-bind-try"))
    assert not {"/etc/shadow", "/etc/hosts", "/etc/resolv.conf"} & {source for source, _ in pairs(asked, "--ro-bind-try")}
    assert asked[asked.index("--remount-ro") + 1] == "/" and asked[-2:] == ["--", "true"]


def test_the_environment_is_named_and_holds_nothing_of_the_agent_s(folder, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-the-real-key")
    monkeypatch.setenv("AWS_CONTAINER_CREDENTIALS_FULL_URI", "http://169.254.170.2/x")
    asked = sandbox.command(folder, ["true"], 7)
    assert dict(pairs(asked, "--setenv")) == sandbox.ENVIRONMENT
    assert "sk-the-real-key" not in " ".join(asked) and "AWS_" not in " ".join(asked)
    started = {}

    def popen(command, **options):
        started.update(options)
    monkeypatch.setattr(sandbox.subprocess, "Popen", popen)
    sandbox.start(folder, ["true"])
    assert started["env"] == {} and started["close_fds"] is True and started["stderr"] is subprocess.DEVNULL


def test_a_folder_is_removed_with_what_was_left_in_it(tmp_path):
    folder = sandbox.Folder(tmp_path)
    locked = folder / "work" / "deep"
    locked.mkdir()
    (locked / "file").write_text("x")
    os.symlink("/etc", folder / "work" / "link")
    locked.chmod(0o500)
    assert folder.remove() is True and list(tmp_path.iterdir()) == []
    assert os.path.isdir("/etc")


def test_a_sandbox_that_holds_is_used(installed, monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(sandbox, "_look", lambda folder, other, port, name: asked.append(other) or dict(GOOD))
    assert sandbox.check(tmp_path) is None
    assert len(asked) == 1 and list(tmp_path.iterdir()) == []  # and what it was tried with is gone


def test_without_the_program_nothing_is_tried(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: None)
    monkeypatch.setattr(sandbox, "_look", lambda *_: pytest.fail("nothing is started"))
    with pytest.raises(Blocked) as blocked:
        sandbox.check(tmp_path)
    assert (blocked.value.step, blocked.value.reason) == ("isolation", "not_installed")


@pytest.mark.parametrize("what", sorted(GOOD))
def test_one_thing_that_does_not_hold_stops_the_work(installed, monkeypatch, tmp_path, what):
    for found in ({**GOOD, what: "something else"}, {name: held for name, held in GOOD.items() if name != what}):
        monkeypatch.setattr(sandbox, "_look", lambda *_, found=found: found)
        with pytest.raises(Blocked) as blocked:
            sandbox.check(tmp_path)
        assert (blocked.value.step, blocked.value.reason) == ("isolation", f"open_{what}")


@pytest.mark.parametrize("answer", [
    (1, b""), (0, b""), (0, b"not json"), (0, b"[]"), (1, json.dumps(GOOD).encode()),
    OSError("no"), subprocess.TimeoutExpired("bwrap", 30),
])
def test_a_sandbox_that_does_not_start_or_does_not_answer_stops_the_work(installed, monkeypatch, tmp_path, answer):
    def run(command, **_):
        if isinstance(answer, Exception):
            raise answer
        return subprocess.CompletedProcess(command, answer[0], stdout=answer[1], stderr=b"")
    monkeypatch.setattr(sandbox.subprocess, "run", run)
    with pytest.raises(Blocked) as blocked:
        sandbox.check(tmp_path)
    assert blocked.value.reason == "not_available"


def test_why_it_did_not_start_is_logged_and_nothing_else_that_was_said(installed, monkeypatch, tmp_path, caplog):
    said = b"something of the attempt's\nbwrap: cannot open /proc/sys/user/max_user_namespaces: Read-only file system\n"
    monkeypatch.setattr(sandbox.subprocess, "run", lambda command, **_: subprocess.CompletedProcess(command, 1, b"", said))
    monkeypatch.setattr(sandbox.logger, "propagate", True)
    with pytest.raises(Blocked):
        sandbox.check(tmp_path)
    assert "bwrap: cannot open /proc/sys/user/max_user_namespaces" in caplog.text and "of the attempt's" not in caplog.text


def _ruling(machine, kind, number, flags=0):
    """What the filter answers to one system call, worked out as the kernel would."""
    steps = list(struct.iter_unpack("<HBBI", sandbox._filter(machine)))
    held, at = {0: number, 4: kind, 16: flags}, 0
    while True:
        code, yes, no, value = steps[at]
        if code == 0x20:
            loaded = held[value]
        elif code == 0x06:
            return value
        else:
            true = {0x15: loaded == value, 0x35: loaded >= value, 0x45: bool(loaded & value)}[code]
            at += yes if true else no
        at += 1


@pytest.mark.parametrize("machine, kind, clone, unshare, clone3, other", [
    ("aarch64", 0xC00000B7, 220, 97, 435, 0x40000028), ("x86_64", 0xC000003E, 56, 272, 435, 0x40000003)])
def test_only_a_new_user_namespace_is_refused(machine, kind, clone, unshare, clone3, other):
    allowed, refused, unknown, killed = 0x7FFF0000, 0x00050001, 0x00050026, 0x80000000
    for number in (clone, unshare):
        assert _ruling(machine, kind, number, 0x10000000) == refused
        assert _ruling(machine, kind, number, 0x10000000 | 0x20000000 | 17) == refused
        assert _ruling(machine, kind, number, 17) == allowed       # a program is started
        assert _ruling(machine, kind, number, 0x003D0F00) == allowed  # and a thread
    assert _ruling(machine, kind, clone3) == unknown
    assert _ruling(machine, kind, 0, 0x10000000) == allowed        # the same bits, to a call that is neither
    assert _ruling(machine, other, unshare, 0x10000000) == killed


def test_a_machine_there_is_no_filter_for_stops_the_work(installed, monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox.platform, "machine", lambda: "riscv64")
    monkeypatch.setattr(sandbox.subprocess, "run", lambda *_, **__: pytest.fail("nothing is started"))
    with pytest.raises(Blocked) as blocked:
        sandbox.check(tmp_path)
    assert blocked.value.reason == "not_available"


# --- the real thing -------------------------------------------------------------------


@real
def test_the_real_sandbox_holds():
    sandbox.check()


@real
def test_each_thing_out_of_reach_would_be_seen_if_it_were_not(monkeypatch):
    """The look from inside is worth something only if it finds what is there."""
    command = sandbox.command

    def without(*options):
        def made(folder, inside, rules):
            return [held for held in command(folder, inside, rules) if held not in options]
        return made
    monkeypatch.setattr(sandbox, "command", without("--unshare-net"))
    with pytest.raises(Blocked) as blocked:
        sandbox.check()
    assert blocked.value.reason in ("open_metadata", "open_agent_port")
    monkeypatch.setattr(sandbox, "command", without("--clearenv"))
    with pytest.raises(Blocked) as blocked:
        sandbox.check()
    assert blocked.value.reason == "open_environment"
    monkeypatch.setattr(sandbox, "command", command)
    with monkeypatch.context() as patched, pytest.raises(Blocked) as blocked:
        patched.setattr(sandbox, "_filter", lambda machine: struct.pack("<HBBI", 0x06, 0, 0, 0x7FFF0000))  # all is allowed
        sandbox.check()
    assert blocked.value.reason == "open_nesting"

    def sharing(folder, inside, rules):
        asked = command(folder, inside, rules)
        at = asked.index("--remount-ro")
        return asked[:at] + ["--ro-bind", str(sandbox.HERE), str(sandbox.HERE)] + asked[at:]
    monkeypatch.setattr(sandbox, "command", sharing)
    with pytest.raises(Blocked) as blocked:
        sandbox.check()
    assert blocked.value.reason == "open_agent_folder"


@real
def test_everything_started_inside_is_gone_with_the_sandbox():
    folder = sandbox.Folder()
    try:
        process = sandbox.start(folder, ["sh", "-c", "setsid sleep 4242 & echo started; exec sleep 4242"])
        assert process.stdout.readline() == b"started\n"
        process.kill()
        process.wait(10)
        for _ in range(50):
            running = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True, check=True).stdout
            if "sleep 4242" not in running:
                break
            time.sleep(0.1)
        assert "sleep 4242" not in running
    finally:
        assert folder.remove()


@real
def test_threads_and_programs_still_start_inside():
    folder = sandbox.Folder()
    try:
        process = sandbox.start(folder, [sandbox.sys.executable, "-c", (
            "import subprocess, threading; t = threading.Thread(target=lambda: print('thread', flush=True)); "
            "t.start(); t.join(); subprocess.run(['echo', 'program'], check=True)")])
        assert process.communicate(timeout=30)[0] == b"thread\nprogram\n" and process.returncode == 0
    finally:
        assert folder.remove()
