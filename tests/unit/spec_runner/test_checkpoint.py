"""The runner's copy of the repository: unpacking it, and telling what changed in it."""

import base64
import hashlib
import io
import json
import os
import tarfile

import pytest

from common.spec_implementation import jobs
from src.spec_runner import checkpoint

SPEC_DIR = "specs/checkout-flow"
TASKS = "# Tasks\n\n- [ ] T001 One\n- [X] T002 [P] Two\n- [x] T003 Three\n* [ ] T004 Four\n"


def archive(files, links=(), top="ExampleOrg-shop-abc1234"):
    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode="w:gz") as packed:
        for path, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"{top}/{path}" if top else path)
            info.size = len(data)
            packed.addfile(info, io.BytesIO(data))
        for path, target in links:
            info = tarfile.TarInfo(f"{top}/{path}")
            info.type, info.linkname = tarfile.SYMTYPE, target
            packed.addfile(info)
    return held.getvalue()


@pytest.fixture
def root(tmp_path):
    found = checkpoint.extract(archive({
        "README.md": "# A shop\n", "src/cart.py": "TOTAL = 0\n", f"{SPEC_DIR}/tasks.md": TASKS,
        ".gitignore": "build/\n", jobs.SKILL_PATHS[0]: "---\nname: specify-implement\n---\nDo the tasks.\n",
    }), tmp_path / "checkout")
    assert checkpoint.prepare(found, "feature/checkout-flow")
    return found


def test_the_runner_and_the_coordinator_look_for_the_command_in_the_same_places():
    assert checkpoint.SKILL_PATHS == jobs.SKILL_PATHS
    assert "/" + checkpoint.SKILL_NAME == jobs.TARGET_SKILL


def test_the_archive_is_unpacked_into_its_one_folder(root, tmp_path):
    assert root.parent == tmp_path / "checkout"
    assert (root / "src/cart.py").read_text() == "TOTAL = 0\n"


@pytest.mark.parametrize("files, links", [
    ({"../outside.txt": "x"}, ()),
    ({"../../outside.txt": "x"}, ()),
    ({"ok.txt": "x"}, [("link", "/etc/passwd")]),
    ({"ok.txt": "x"}, [("link", "../../outside")]),
])
def test_an_archive_that_reaches_outside_its_folder_is_refused(tmp_path, files, links):
    with pytest.raises(checkpoint.Unusable):
        checkpoint.extract(archive(files, links), tmp_path / "checkout")
    assert not (tmp_path / "outside.txt").exists() and not (tmp_path / "outside").exists()


def test_what_is_not_an_archive_of_one_repository_is_refused(tmp_path):
    for number, data in enumerate((b"not an archive", archive({"a.txt": "x"}, top=""))):
        with pytest.raises(checkpoint.Unusable) as refused:
            checkpoint.extract(data, tmp_path / str(number))
        assert refused.value.reason == "checkout_unreadable"


def test_the_checkout_is_a_repository_on_the_job_s_branch(root):
    head = (root / ".git/HEAD").read_text().strip()
    assert head == "ref: refs/heads/feature/checkout-flow"


def test_the_command_is_found_only_where_it_may_be_defined(root):
    path, digest = checkpoint.skill(root)
    assert path == jobs.SKILL_PATHS[0]
    assert digest == hashlib.sha256((root / path).read_bytes()).hexdigest()
    (root / path).unlink()
    like = root / ".claude/skills/speckit-implement/SKILL.md"
    like.parent.mkdir(parents=True)
    like.write_text("---\nname: speckit-implement\n---\n")
    assert checkpoint.skill(root) is None  # a like-named skill is not the command


def test_tasks_are_read_with_which_are_done(root):
    assert checkpoint.tasks(root, SPEC_DIR) == (["T001", "T002", "T003", "T004"], ["T002", "T003"])
    assert checkpoint.tasks(root, "specs/nothing") == (None, None)


def test_changes_are_what_differs_and_are_packed_as_the_coordinator_reads_them(root):
    before = checkpoint.snapshot(root)
    (root / "src/cart.py").write_text("TOTAL = 1\n")
    (root / "src/receipt.py").write_bytes(b"\xff\x00binary")
    (root / "README.md").unlink()
    (root / "build").mkdir()
    (root / "build/out.bin").write_text("ignored by the repository")
    changes, now = checkpoint.changed(before, root, limit=1000)
    assert changes == {"README.md": None, "src/cart.py": b"TOTAL = 1\n", "src/receipt.py": b"\xff\x00binary"}
    assert checkpoint.changed(now, root, limit=1000)[0] == {}
    packed = json.loads(checkpoint.pack(changes))
    assert packed == {"version": 1, "changes": [
        {"path": "README.md", "delete": True},
        {"path": "src/cart.py", "content": base64.b64encode(b"TOTAL = 1\n").decode()},
        {"path": "src/receipt.py", "content": base64.b64encode(b"\xff\x00binary").decode()}]}


@pytest.mark.parametrize("path, reason", [
    (".github/workflows/ci.yml", "workflow_file"),
    (".github/workflows/nested/ci.yml", "workflow_file"),
])
def test_a_change_that_could_never_be_published_is_refused_with_its_reason(root, path, reason):
    before = checkpoint.snapshot(root)
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text("on: push\n")
    with pytest.raises(checkpoint.Unusable) as refused:
        checkpoint.changed(before, root, limit=1000)
    assert refused.value.reason == reason


def test_a_new_link_is_not_followed_and_not_published(root):
    before = checkpoint.snapshot(root)
    os.symlink("/proc/self/environ", root / "src/env.txt")
    with pytest.raises(checkpoint.Unusable) as refused:
        checkpoint.changed(before, root, limit=10_000_000)
    assert refused.value.reason == "unsupported_file"


def test_changes_larger_than_the_coordinator_takes_are_refused(root):
    before = checkpoint.snapshot(root)
    (root / "big.txt").write_text("x" * 2000)
    with pytest.raises(checkpoint.Unusable) as refused:
        checkpoint.changed(before, root, limit=1000)
    assert refused.value.reason == "too_large"


# --- acknowledgements -------------------------------------------------------------


def test_an_acknowledgement_is_taken_only_for_the_unit_it_answers():
    parent, sha = "a" * 40, "b" * 40
    ack = {"job_id": "job-1", "sha": sha, "parent": parent, "status": "checkpoint", "task_ids": ["T001"], "order": 1}
    assert checkpoint.acknowledged(ack, "job-1", parent, "checkpoint") == sha
    for change in ({"job_id": "job-2"}, {"parent": "c" * 40}, {"status": "validated_complete"},
                   {"sha": "feature/x"}, {"sha": None}, {"blocked": True}):
        assert checkpoint.acknowledged({**ack, **change}, "job-1", parent, "checkpoint") is None
    for held in (None, "ok", [], {}):
        assert checkpoint.acknowledged(held, "job-1", parent, "checkpoint") is None
