"""Saying that a run was queued, so that nobody waits for the schedule."""

import json

import pytest

from common.spec_implementation import logs, nudge

SOURCE = "stack.spec-implementation"


class Bus:
    def __init__(self, answer=None, error=None):
        self.sent, self.answer, self.error = [], answer or {"FailedEntryCount": 0}, error

    def put_events(self, Entries):  # noqa: N803 - as boto3 has it
        self.sent += Entries
        if self.error:
            raise self.error
        return self.answer


@pytest.fixture
def lines(monkeypatch):
    held = []
    monkeypatch.setenv(nudge.ENV_SOURCE, SOURCE)
    monkeypatch.setattr(logs, "_sink", lambda event, facts: held.append((event, facts)))
    return held


def test_one_event_goes_out_under_this_deployment_s_name_and_says_nothing_more(lines):
    bus = Bus()
    assert nudge.send(bus)
    assert bus.sent == [{"Source": SOURCE, "DetailType": nudge.DETAIL_TYPE, "Detail": "{}"}]
    assert nudge.is_one({"source": SOURCE, "detail-type": nudge.DETAIL_TYPE})


@pytest.mark.parametrize("bus", [Bus({"FailedEntryCount": 1}), Bus(error=RuntimeError("SECRET"))])
def test_one_that_is_not_taken_is_logged_and_never_raised(lines, bus):
    assert nudge.send(bus) is False
    [(event, facts)] = lines
    assert event == "nudged" and facts["outcome"] == "not_sent" and "SECRET" not in json.dumps(facts)


def test_without_a_name_nothing_is_sent_and_no_event_is_its_own(monkeypatch):
    monkeypatch.delenv(nudge.ENV_SOURCE, raising=False)
    bus = Bus()
    assert nudge.send(bus) is False and bus.sent == []
    assert not nudge.is_one({"source": None, "detail-type": nudge.DETAIL_TYPE})
