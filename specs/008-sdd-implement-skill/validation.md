# Validation: Make sdd-implement a Skill

What was checked, when, and what came of it. See [tasks.md](tasks.md) for the tasks and [quickstart.md](quickstart.md) for the steps.

## Baseline (T001)

| | |
|---|---|
| Commit | `4544ff0` on `main`, before any code of this feature |
| Command | The whole of `tests/unit`, with Python 3.14, split over four processes |
| Result | 2,596 passed, 9 skipped |

This is the expected baseline, with no difference.

## Changed tests (SC-004)

Every test that was removed, and every expected result that was changed. A test whose *call* changed and whose expected result did not is not listed.

| Test | Change | Reason | Requirement |
|---|---|---|---|
| `test_start_scenarios.py`: `test_a_check_that_could_not_be_read_is_unavailable_not_failed_and_not_passed`, the case of the Plan's pull request | It is now a test of its own, `test_a_plan_pull_request_that_could_not_be_read_stops_before_the_check`. The outcome is `unresolved` (GitHub could not be read) instead of a question about the Plan. | The issue's pull requests are now also a source for finding the spec, and a source that cannot be read stops the request. | FR-012 |
