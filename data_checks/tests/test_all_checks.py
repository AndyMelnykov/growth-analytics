"""Safety net over every registered check; each later task adds checks and this file covers them."""
from __future__ import annotations

import pytest

from data_checks.model import Status
from data_checks.registry import all_checks
from data_checks.snapshot import SOURCE_FILES
from data_checks.tests.fixture_data import FIXTURE_CONFIG, garbage_snapshot, make_snapshot

EXPECTED_ON_CLEAN = {"G1": Status.SKIPPED, "G6": Status.SKIPPED}  # everything else PASS


@pytest.mark.parametrize("chk", all_checks(), ids=lambda c: c.check_id)
def test_clean_fixture(chk):
    assert chk.evaluate(make_snapshot(), FIXTURE_CONFIG).status == EXPECTED_ON_CLEAN.get(chk.check_id, Status.PASS)


@pytest.mark.parametrize("chk", all_checks(), ids=lambda c: c.check_id)
def test_no_check_crashes_on_garbage(chk):
    assert chk.evaluate(garbage_snapshot(), FIXTURE_CONFIG).status != Status.ERRORED


@pytest.mark.parametrize("chk", all_checks(), ids=lambda c: c.check_id)
def test_no_check_crashes_on_empty_snapshot(chk):
    empty = make_snapshot(metadata=None, **{s: [] for s in SOURCE_FILES})
    assert chk.evaluate(empty, FIXTURE_CONFIG).status != Status.ERRORED
