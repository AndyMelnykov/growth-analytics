from __future__ import annotations

import pytest

from data_checks.model import Status
from data_checks.tests.fixture_data import CLEAN, append, edit, make_snapshot, remove, run

CASES = [
    ("B1", lambda: make_snapshot(user_signups=append("user_signups", {**CLEAN["user_signups"][3], "email": "user5@example.com"})), 1),
    ("B1", lambda: make_snapshot(user_signups=edit("user_signups", 1, email="user1@example.com")), 1),
    ("B2", lambda: make_snapshot(subscription_events=edit("subscription_events", 4, event_id=4)), 1),
    ("B3", lambda: make_snapshot(feature_releases=append("feature_releases", dict(CLEAN["feature_releases"][1]))), 1),
    ("B3", lambda: make_snapshot(feature_releases=edit("feature_releases", 2, name="rtc")), 1),
    ("B4", lambda: make_snapshot(feature_usage_events=append("feature_usage_events", dict(CLEAN["feature_usage_events"][0]))), 1),
    ("C1", lambda: make_snapshot(feature_usage_events=edit("feature_usage_events", 0, user_id=99)), 1),
    ("C1", lambda: make_snapshot(conversions=edit("conversions", 1, user_id=99)), 1),
    ("C2", lambda: make_snapshot(feature_usage_events=edit("feature_usage_events", 0, feature_id=9)), 1),
    ("C2", lambda: make_snapshot(feature_usage_events=edit("feature_usage_events", 3, feature_name="real_time_collab")), 1),
    ("C3", lambda: make_snapshot(subscription_events=remove("subscription_events", 1)), 1),
    ("C3", lambda: make_snapshot(subscription_events=append("subscription_events", {**CLEAN["subscription_events"][0], "event_id": 6})), 1),
]


@pytest.mark.parametrize("check_id, factory, expected", CASES)
def test_check_flags_the_edit(check_id, factory, expected):
    r = run(check_id, factory())
    assert r.status == Status.FAIL and r.violation_count == expected
