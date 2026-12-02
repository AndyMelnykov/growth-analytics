from __future__ import annotations

from dataclasses import replace

from data_checks.model import Status
from data_checks.tests.fixture_data import CLEAN, FIXTURE_CONFIG, append, edit, make_snapshot, remove, run


def test_g1_skips_without_baseline_and_flags_large_change():
    assert run("G1", make_snapshot()).status == Status.SKIPPED
    ok = replace(FIXTURE_CONFIG, baseline_row_counts={"user_signups": 4})
    bad = replace(FIXTURE_CONFIG, baseline_row_counts={"user_signups": 10, "conversions": 0})
    assert run("G1", make_snapshot(), ok).status == Status.PASS
    r = run("G1", make_snapshot(), bad)
    assert (r.status, r.violation_count, r.metric) == (Status.FAIL, 1, 0.6)


def test_g2_gap():
    rows = edit("user_signups", 2, signup_date="2024-03-15")
    rows[3]["signup_date"] = "2024-03-15"
    r = run("G2", make_snapshot(user_signups=rows))
    assert (r.status, r.violation_count) == (Status.FAIL, 1)  # 64-day gap > 30


def test_g2_spike():
    days = ["2024-01-10", "2024-01-11"] + ["2024-01-12"] * 5
    signups = [
        {**CLEAN["user_signups"][0], "user_id": i + 1, "email": f"user{i + 1}@example.com", "signup_date": d}
        for i, d in enumerate(days)
    ]
    r = run("G2", make_snapshot(user_signups=signups), replace(FIXTURE_CONFIG, spike_factor=4.0))
    assert (r.status, r.violation_count) == (Status.FAIL, 1)


def test_g3_default_band_flags_fixture_share():
    r = run("G3", make_snapshot(), replace(FIXTURE_CONFIG, unattributed_share_band=(0.03, 0.07)))
    assert (r.status, r.metric) == (Status.FAIL, 0.25)


def test_g4_converter_without_usage():
    r = run("G4", make_snapshot(feature_usage_events=remove("feature_usage_events", 3)))
    assert (r.status, r.metric) == (Status.FAIL, 0.5)


def test_g5_usage_after_cancellation():
    late = {"timestamp": "2024-06-10 10:00:00", "user_id": 2, "feature_id": 2, "feature_name": "ai_insights", "event_type": "use"}
    r = run("G5", make_snapshot(feature_usage_events=append("feature_usage_events", late)))
    assert (r.status, r.metric) == (Status.FAIL, 1.0)


def test_g6_signal_direction():
    assert run("G6", make_snapshot()).status == Status.SKIPPED
    good = replace(FIXTURE_CONFIG, best_channel="referral", worst_channels=("organic_search",))
    assert run("G6", make_snapshot(), good).status == Status.PASS
    assert run("G6", make_snapshot(), replace(FIXTURE_CONFIG, best_channel="organic_search")).status == Status.FAIL
