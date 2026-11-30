from __future__ import annotations

import pytest

from data_checks.model import Status
from data_checks.tests.fixture_data import CLEAN_METADATA, edit, make_snapshot, run

CASES = [
    ("D1", lambda: make_snapshot(conversions=edit("conversions", 0, signup_date="2024-01-11", days_to_convert=9)), 1),
    ("D2", lambda: make_snapshot(conversions=edit("conversions", 1, days_to_convert=59)), 1),
    ("D3", lambda: make_snapshot(subscription_events=edit("subscription_events", 0, plan="enterprise")), 1),
    ("D3", lambda: make_snapshot(subscription_events=edit("subscription_events", 1, event_date="2024-03-11")), 1),
    ("D4", lambda: make_snapshot(conversions=edit("conversions", 1, used_real_time_collab=True)), 1),
    ("D6", lambda: make_snapshot(metadata={**CLEAN_METADATA, "users_with_real_time_collab": [1], "percentage": 0.25}), 1),
    ("D6", lambda: make_snapshot(metadata={**CLEAN_METADATA, "per_feature_adoption": {"real_time_collab": 2, "ai_insights": 3}}), 1),
]


@pytest.mark.parametrize("check_id, factory, expected", CASES)
def test_check_flags_the_edit(check_id, factory, expected):
    r = run(check_id, factory())
    assert r.status == Status.FAIL and r.violation_count == expected


def test_d5_measures_flag_set_by_post_conversion_use():
    snap = make_snapshot(feature_usage_events=edit("feature_usage_events", 1, timestamp="2024-02-01 10:00:00"))
    r = run("D5", snap)
    assert (r.status, r.metric, r.violation_count) == (Status.FAIL, 0.5, 1)
    assert run("D5", make_snapshot()).metric == 0.0


def test_d6_skipped_without_metadata():
    assert run("D6", make_snapshot(metadata=None)).status == Status.SKIPPED
