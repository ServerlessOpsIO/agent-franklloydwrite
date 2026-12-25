"""The sandbox an attempt runs in: what it is made with, and that one that does not hold is not used.

The last part starts the real thing. It needs Linux and Bubblewrap that may
make namespaces, and is skipped where there is none, as on a Mac.
"""

import json
import os
import subprocess
import sys
import time

import pytest

import sandbox
from common.spec_implementation import Blocked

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
    asked = sandbox.command(folder, ["true"])
    for option in ("--unshare-user", "--unshare-pid", "--unshare-net", "--unshare-ipc", "--disable-userns", "--clearenv",
                   "--die-with-parent", "--new-session"):
        assert option in asked, option
    assert pairs(asked, "--cap-drop", 1) == [("ALL",)] and "--cap-add" not in asked and "--share-net" not in asked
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
    asked = sandbox.command(folder, ["true"])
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


# --- the real thing -------------------------------------------------------------------


def _available():
    if sys.platform != "linux" or sandbox.shutil.which(sandbox.BWRAP) is None:
        return False
    try:
        sandbox.check()
    except Blocked as blocked:
        return blocked.reason != "not_available"
    return True


real = pytest.mark.skipif(not _available(), reason="needs Linux, and Bubblewrap that may make namespaces")


@real
def test_the_real_sandbox_holds():
    sandbox.check()


@real
def test_each_thing_out_of_reach_would_be_seen_if_it_were_not(monkeypatch):
    """The look from inside is worth something only if it finds what is there."""
    command = sandbox.command

    def without(*options):
        def made(folder, inside):
            return [held for held in command(folder, inside) if held not in options]
        return made
    monkeypatch.setattr(sandbox, "command", without("--unshare-net"))
    with pytest.raises(Blocked) as blocked:
        sandbox.check()
    assert blocked.value.reason in ("open_metadata", "open_agent_port")
    monkeypatch.setattr(sandbox, "command", without("--clearenv"))
    with pytest.raises(Blocked) as blocked:
        sandbox.check()
    assert blocked.value.reason == "open_environment"
    monkeypatch.setattr(sandbox, "command", without("--disable-userns"))
    with pytest.raises(Blocked) as blocked:
        sandbox.check()
    assert blocked.value.reason == "open_nesting"

    def sharing(folder, inside):
        asked = command(folder, inside)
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
