from __future__ import annotations

import pytest

from data_checks.model import Status
from data_checks.tests.fixture_data import CLEAN, edit, make_snapshot, run


def _chain_edit(index: int, mrr: int) -> list[dict]:
    """Set row `index`'s mrr and the next event's previous_mrr to match, so only the target check fails."""
    rows = edit("subscription_events", index, mrr=mrr)
    rows[index + 1]["previous_mrr"] = mrr
    return rows


CASES = [
    ("F1", lambda: make_snapshot(subscription_events=edit("subscription_events", 3, previous_mrr=97)), 1),
    ("F1", lambda: make_snapshot(subscription_events=edit("subscription_events", 3, previous_plan="enterprise")), 1),
    ("F2", lambda: make_snapshot(subscription_events=_chain_edit(2, mrr=40)), 1),  # seats_expanded with mrr down
    ("F2", lambda: make_snapshot(subscription_events=edit("subscription_events", 4, mrr=10)), 1),
    ("F2", lambda: make_snapshot(subscription_events=edit("subscription_events", 3, event_type="plan_downgraded")), 1),
    ("F3", lambda: make_snapshot(subscription_events=_chain_edit(2, mrr=0)), 1),
    ("F5", lambda: make_snapshot(subscription_events=_chain_edit(2, mrr=2500)), 1),
]


@pytest.mark.parametrize("check_id, factory, expected", CASES)
def test_check_flags_the_edit(check_id, factory, expected):
    r = run(check_id, factory())
    assert r.status == Status.FAIL and r.violation_count == expected


def test_subscription_checks_ignore_file_order():
    snap = make_snapshot(subscription_events=list(reversed(CLEAN["subscription_events"])))
    assert all(run(i, snap).status == Status.PASS for i in ("E3", "F1", "F2", "F3", "F5"))


def test_same_day_events_ordered_by_event_id():
    rows = edit("subscription_events", 2, event_date="2024-01-20")  # expansion on the start day, id 3 > id 1
    assert all(run(i, make_snapshot(subscription_events=rows)).status == Status.PASS for i in ("E3", "F1", "F2"))


@pytest.mark.parametrize("check_id", ["F1", "F2", "F3", "F5"])
def test_unparseable_values_are_left_to_a3(check_id):
    # A string mrr is A3's concern: no F check may fail or crash on it.
    rows = edit("subscription_events", 2, mrr="98")
    assert run(check_id, make_snapshot(subscription_events=rows)).status != Status.ERRORED
    assert run("A3", make_snapshot(subscription_events=rows)).status == Status.FAIL
