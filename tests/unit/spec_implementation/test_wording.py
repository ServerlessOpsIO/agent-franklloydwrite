"""Saying what stopped and why, so that the person who asked can tell.

FR-007 and SC-003 in specs/006-agentcore-direct-implementation/spec.md.
"""

import ast
from pathlib import Path

import pytest

from common.spec_implementation import wording

SRC = Path(__file__).resolve().parents[3] / "src"
SOURCES = [*(SRC / "common/common/spec_implementation").glob("*.py"), *(SRC / "agent/attempt").glob("*.py"),
           SRC / "agent/sandbox.py", SRC / "agent/direct_execution.py"]


def stops():
    """Return each (step, reason) the code itself can stop at, as far as it is written out where it is raised."""
    found = set()
    for source in SOURCES:
        for node in ast.walk(ast.parse(source.read_text())):
            name = getattr(getattr(node, "func", None), "id", None)
            if name not in ("Blocked", "Stop", "Unusable"):
                continue
            given = [arg.value if isinstance(arg, ast.Constant) else None for arg in node.args]
            step, reason = ([None] + given if name == "Unusable" else given + [None, None])[:2]
            found.add((step, reason))
    return sorted((step or "", reason or "") for step, reason in found)


def test_the_sources_are_read():
    assert ("skill", "missing_command") in stops() and ("", "checkout_too_large") in stops() and len(stops()) > 40


@pytest.mark.parametrize("step, reason", stops())
def test_everything_the_code_stops_at_has_words(step, reason):
    assert not step or step in wording.STEPS
    assert not reason or reason in wording.REASONS


def test_a_stop_names_the_step_the_reason_and_how_to_go_on_and_claims_nothing():
    said = wording.notice("blocked", {"spec": "acme/shop:specs/a", "step": "isolation", "reason": "not_available",
                                      "confirmed": [], "again": "Please work on acme/shop#7"})
    assert "stopped at keeping the work apart" in said and "cannot be kept apart" in said
    assert "Nothing had been written" in said and "Please work on acme/shop#7" in said
    assert "ready" not in said and "complete" not in said and "finished" not in said


def test_a_reason_only_the_repository_knows_is_named_as_it_is():
    said = wording.notice("blocked", {"spec": "acme/shop:specs/a", "step": "lint", "reason": "missing_tool",
                                      "source": "skill"})
    assert "`lint`" in said and "`missing_tool`" in said and "The repository's command reported it" in said


def test_a_boundary_with_a_hole_in_it_is_said_to_be_one():
    said = wording.notice("blocked", {"spec": "acme/shop:specs/a", "step": "isolation", "reason": "open_metadata"})
    assert "does not hold here" in said and "open_metadata" in said
