from __future__ import annotations

import pytest

from data_checks.model import Status
from data_checks.snapshot import load_snapshot
from data_checks.tests.fixture_data import edit, make_snapshot, run, write_raw


def _rename(rows: list[dict], index: int, old: str, new: str) -> list[dict]:
    rows[index][new] = rows[index].pop(old)
    return rows


CASES = [
    ("A2", lambda: make_snapshot(user_signups=_rename(edit("user_signups", 0), 0, "signup_date", "signup_dt")), 1),
    ("A2", lambda: make_snapshot(conversions=edit("conversions", 0, extra_field=1)), 1),
    ("A3", lambda: make_snapshot(conversions=edit("conversions", 0, mrr="49")), 1),
    ("A3", lambda: make_snapshot(feature_usage_events=edit("feature_usage_events", 0, timestamp="2024-03-05T09:00:00")), 1),
    ("A3", lambda: make_snapshot(conversions=edit("conversions", 0, used_real_time_collab="true")), 1),
    ("A4", lambda: make_snapshot(user_signups=edit("user_signups", 1, industry=None)), 1),
    ("A4", lambda: make_snapshot(subscription_events=edit("subscription_events", 2, previous_plan=None)), 1),
    ("A5", lambda: make_snapshot(user_signups=edit("user_signups", 0, company_size="10-50")), 1),
    ("A5", lambda: make_snapshot(marketing_attribution=edit("marketing_attribution", 0, campaign="google_brand")), 1),
    ("A5", lambda: make_snapshot(feature_usage_events=edit("feature_usage_events", 0, event_type="click")), 1),
]


@pytest.mark.parametrize("check_id, factory, expected", CASES)
def test_check_flags_the_edit(check_id, factory, expected):
    r = run(check_id, factory())
    assert r.status == Status.FAIL and r.violation_count == expected


def test_a1_missing_file_bad_line_and_empty_file(tmp_path):
    raw = write_raw(tmp_path)
    (raw / "conversions.jsonl").unlink()
    (raw / "marketing_attribution.jsonl").write_text("")
    with open(raw / "user_signups.jsonl", "a", encoding="utf-8") as f:
        f.write("not json\n")
    r = run("A1", load_snapshot(raw))
    assert (r.status, r.violation_count) == (Status.FAIL, 3)
