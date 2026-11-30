from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from data_checks.checks.temporal import user_event_chains
from data_checks.model import Status
from data_checks.tests.fixture_data import FIXTURE_CONFIG, append, edit, make_snapshot, run

CASES = [
    ("E1", lambda: make_snapshot(marketing_attribution=edit("marketing_attribution", 0, first_touch_date="2024-01-11")), 1),
    ("E1", lambda: make_snapshot(marketing_attribution=edit("marketing_attribution", 0, first_touch_date="2023-12-01")), 1),  # 40-day lag
    ("E2", lambda: make_snapshot(conversions=edit("conversions", 0, conversion_date="2024-01-05")), 1),
    ("E2", lambda: make_snapshot(feature_usage_events=edit("feature_usage_events", 1, timestamp="2024-01-12 10:00:00")), 1),  # before RTC release
    ("E2", lambda: make_snapshot(feature_usage_events=edit("feature_usage_events", 2, timestamp="2024-01-20 12:00:00")), 1),  # before user 3 signup
    ("E3", lambda: make_snapshot(subscription_events=append("subscription_events", {"event_id": 6, "user_id": 2, "event_date": "2024-07-01", "event_type": "seats_expanded", "plan": "enterprise", "mrr": 2100, "previous_plan": "enterprise", "previous_mrr": 2000})), 1),
    ("E3", lambda: make_snapshot(subscription_events=edit("subscription_events", 2, event_id=9)), 1),
    ("E4", lambda: make_snapshot(user_signups=edit("user_signups", 3, signup_date="2025-01-05")), 1),
    ("E4", lambda: make_snapshot(feature_releases=edit("feature_releases", 2, release_date="2024-01-01")), 1),
]


@pytest.mark.parametrize("check_id, factory, expected", CASES)
def test_check_flags_the_edit(check_id, factory, expected):
    r = run(check_id, factory())
    assert r.status == Status.FAIL and r.violation_count == expected


def test_e4_future_dates_judged_against_as_of():
    snap = make_snapshot(user_signups=edit("user_signups", 3, signup_date="2024-06-01"))
    assert run("E4", snap, replace(FIXTURE_CONFIG, as_of=date(2024, 5, 31))).violation_count >= 1


def test_e2_row_breaking_two_rules_counts_once():
    # before user 1's signup (2024-01-10) and before the RTC release (2024-01-15)
    snap = make_snapshot(feature_usage_events=edit("feature_usage_events", 1, timestamp="2024-01-05 10:00:00"))
    assert run("E2", snap).violation_count == 1


def test_user_event_chains_sorts_by_date_then_event_id_and_skips_unparseable():
    rows = [
        {"event_id": 7, "user_id": 1, "event_date": "2024-01-02"},
        {"event_id": 9, "user_id": 1, "event_date": "2024-01-01"},
        {"event_id": 8, "user_id": 1, "event_date": "2024-01-02"},
        {"event_id": 5, "user_id": 1, "event_date": "bad"},
        {"event_id": None, "user_id": 1, "event_date": "2024-01-03"},
        {"event_id": 1, "user_id": 2, "event_date": "2024-01-01"},
    ]
    chains = user_event_chains(make_snapshot(subscription_events=rows))
    assert [e["event_id"] for e in chains[1]] == [9, 7, 8]
    assert [e["event_id"] for e in chains[2]] == [1]
