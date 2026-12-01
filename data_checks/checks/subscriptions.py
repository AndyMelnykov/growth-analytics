"""F1, F2, F3, F5: subscription event sequence and MRR.

F1 walks each user's chain in (event_date, event_id) order, the same order E3 uses. F2, F3 and
F5 judge each event on its own, so they do not depend on the order of rows in the file. A value
that cannot be parsed (A3's concern) is skipped, never reported here.
"""
from __future__ import annotations

from data_checks.checks.temporal import user_event_chains
from data_checks.config import CheckConfig
from data_checks.model import Finding, Severity
from data_checks.registry import check
from data_checks.snapshot import Snapshot, as_int

CANCELLED = "subscription_cancelled"


def _events(snap: Snapshot) -> list[tuple[int, dict]]:
    return list(enumerate(snap.records.get("subscription_events", []), start=1))


def _label(n: int, row: dict) -> str:
    return f"subscription_events row {n}: event_id {row.get('event_id')} ({row.get('event_type')})"


def _is_plan(value: object) -> bool:
    """A plan field holds a string or null; anything else is A3's concern."""
    return value is None or isinstance(value, str)


@check("F1", "Each event starts from the plan and MRR the previous event ended on", Severity.ERROR)
def chain_continuity(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = []
    for user_id, chain in sorted(user_event_chains(snap).items()):
        for earlier, later in zip(chain, chain[1:]):
            label = f"user {user_id}: event_id {later['event_id']} after {earlier['event_id']}"
            ended_mrr, started_mrr = as_int(earlier.get("mrr")), as_int(later.get("previous_mrr"))
            if ended_mrr is not None and started_mrr is not None and started_mrr != ended_mrr:
                violations.append(f"{label}: previous_mrr {started_mrr} != mrr {ended_mrr}")
            ended_plan, started_plan = earlier.get("plan"), later.get("previous_plan")
            if _is_plan(ended_plan) and _is_plan(started_plan) and started_plan != ended_plan:
                violations.append(f"{label}: previous_plan {started_plan!r} != plan {ended_plan!r}")
    return Finding(violations)


def _type_mismatches(row: dict) -> list[str]:
    """Why the event's own plan and MRR change does not fit its event_type."""
    kind = row.get("event_type")
    plan, previous_plan = row.get("plan"), row.get("previous_plan")
    mrr, previous_mrr = as_int(row.get("mrr")), as_int(row.get("previous_mrr"))
    plans_known = _is_plan(plan) and _is_plan(previous_plan)
    reasons = []

    def expect_direction(direction: str) -> None:
        if mrr is None or previous_mrr is None:
            return
        if (direction == "up" and mrr <= previous_mrr) or (direction == "down" and mrr >= previous_mrr):
            reasons.append(f"mrr {previous_mrr} -> {mrr} is not {direction}")

    def expect_plans(before: str, after: str) -> None:
        if plans_known and (previous_plan, plan) != (before, after):
            reasons.append(f"plan {previous_plan!r} -> {plan!r}, expected {before!r} -> {after!r}")

    def expect_same_plan() -> None:
        if plans_known and plan != previous_plan:
            reasons.append(f"plan {previous_plan!r} -> {plan!r} changed")

    if kind == "plan_upgraded":
        expect_plans("pro", "enterprise")
        expect_direction("up")
    elif kind == "plan_downgraded":
        expect_plans("enterprise", "pro")
        expect_direction("down")
    elif kind == "seats_expanded":
        expect_same_plan()
        expect_direction("up")
    elif kind == "seats_contracted":
        expect_same_plan()
        expect_direction("down")
    elif kind == CANCELLED:
        if mrr is not None and mrr != 0:
            reasons.append(f"cancellation has mrr {mrr}, expected 0")
        if plan is not None and _is_plan(plan):
            reasons.append(f"cancellation has plan {plan!r}, expected null")
    elif kind == "subscription_started":
        if previous_plan is not None or row.get("previous_mrr") is not None:
            reasons.append("start has a previous plan or mrr")
    return reasons


@check("F2", "Event type matches the plan and MRR change", Severity.ERROR)
def event_type_matches_change(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = []
    for n, row in _events(snap):
        reasons = _type_mismatches(row)
        if reasons:
            violations.append(f"{_label(n, row)}: {'; '.join(reasons)}")
    return Finding(violations)


@check("F3", "MRR is positive on every event except cancellations", Severity.ERROR)
def mrr_positive(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = []
    for n, row in _events(snap):
        mrr = as_int(row.get("mrr"))
        if row.get("event_type") != CANCELLED and mrr is not None and mrr <= 0:
            violations.append(f"{_label(n, row)}: mrr {mrr} is not positive")
    return Finding(violations)


@check("F5", "MRR lies inside the plan's expected band", Severity.WARN)
def mrr_within_plan_band(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = []
    for n, row in _events(snap):
        plan, mrr = row.get("plan"), as_int(row.get("mrr"))
        if row.get("event_type") == CANCELLED or not isinstance(plan, str) or mrr is None:
            continue
        band = cfg.plan_mrr_bands.get(plan)
        if band is not None and not band[0] <= mrr <= band[1]:
            violations.append(f"{_label(n, row)}: mrr {mrr} is outside the {plan} band {band[0]}..{band[1]}")
    return Finding(violations)
