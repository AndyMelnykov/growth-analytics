"""Run every registered check against the committed snapshot in data/raw.

These are test fixtures, not a runner: the package deliberately ships no code
that loops over the checks and turns results into an exit code.
"""
from __future__ import annotations

from datetime import date

import pytest

from data_checks import (
    DEFAULT_RAW_DIR,
    CheckConfig,
    Status,
    all_checks,
    get_check,
    load_snapshot,
    row_counts,
)

pytestmark = pytest.mark.skipif(
    not (DEFAULT_RAW_DIR / "user_signups.jsonl").exists(),
    reason="data/raw is not present",
)

AS_OF = date(2026, 11, 26)

EXPECTED_IDS = {"A1", "A2", "A3", "A4", "A5", "B1", "B2", "B3", "B4", "C1", "C2", "C3", "D1", "D2", "D3", "D4", "D5", "D6",
                "E1", "E2", "E3", "E4", "F1", "F2", "F3", "F5", "G1", "G2", "G3", "G4", "G5", "G6"}


@pytest.fixture(scope="module")
def snap():
    return load_snapshot(DEFAULT_RAW_DIR)


@pytest.fixture(scope="module")
def results(snap):
    cfg = CheckConfig(as_of=AS_OF)
    return {c.check_id: c.evaluate(snap, cfg) for c in all_checks()}


def test_registry_is_exactly_the_reviewed_list():
    assert {c.check_id for c in all_checks()} == EXPECTED_IDS


def test_every_check_passes_on_the_committed_snapshot_except_the_known_two(results):
    # G1 has no baseline. F5 (warn) is a known open finding: seat expansions take MRR above the
    # conversion-calibrated plan bands (see docs/data_checks.md). Any other change is a real change.
    assert {i: r.status for i, r in results.items() if r.status != Status.PASS} == {
        "F5": Status.FAIL,
        "G1": Status.SKIPPED,
    }
    assert results["F5"].violation_count == 58


def test_measured_metrics_match_the_2026_11_26_profile(results):
    assert results["D5"].metric == pytest.approx(148 / 1526, abs=1e-4)
    assert results["G3"].metric == pytest.approx(226 / 5000, abs=1e-4)
    assert results["G4"].metric == pytest.approx(133 / 1526, abs=1e-4)
    assert results["G5"].metric == pytest.approx(115 / 253, abs=1e-4)


def test_baseline_from_row_counts_round_trips(snap):
    cfg = CheckConfig(as_of=AS_OF, baseline_row_counts=row_counts(snap))
    assert get_check("G1").evaluate(snap, cfg).status == Status.PASS
