"""Test setup that must run before the agent module is imported, and shared fixtures."""

import os

# main.py refuses to start without MODEL_ID. The tests replace the model with a
# fake, so any value works here.
os.environ.setdefault("MODEL_ID", "test.provider.model")

import pytest


@pytest.fixture
def state():
    """Stand in for the agent's state."""
    import example
    return example.FakeState()


@pytest.fixture
def test_skill(monkeypatch):
    """Give the agent the tests' own skill in place of its real ones."""
    import example
    import loader
    monkeypatch.setattr(loader, "SKILLS", example.SKILLS)
    return example.SKILLS[example.SKILL]
