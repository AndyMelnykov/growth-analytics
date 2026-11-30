"""E1-E4: dates are plausible and events happen in a sensible order.

A value that cannot be parsed (a null, a wrong type) is A3's or A4's concern, so these
checks skip it. Subscription events are ordered by (event_date, event_id), never by
their position in the file.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from data_checks.config import CheckConfig
from data_checks.model import Finding, Severity
from data_checks.registry import check
from data_checks.snapshot import Snapshot, as_date, as_int, as_timestamp

# source -> date fields; usage "timestamp" is a timestamp, the rest are plain dates.
DATE_FIELDS: dict[str, tuple[str, ...]] = {
    "user_signups": ("signup_date",),
    "marketing_attribution": ("first_touch_date",),
    "conversions": ("conversion_date", "signup_date"),
    "subscription_events": ("event_date",),
    "feature_releases": ("release_date",),
}


def user_event_chains(snap: Snapshot) -> dict[object, list[dict]]:
    """user_id -> that user's subscription events sorted by (event_date, event_id).

    Events whose user_id, event_date or event_id cannot be parsed are left out.
    """
    keyed: dict[int, list[tuple[date, int, dict]]] = defaultdict(list)
    for row in snap.records.get("subscription_events", []):
        user_id, day, event_id = as_int(row.get("user_id")), as_date(row.get("event_date")), as_int(row.get("event_id"))
        if user_id is not None and day is not None and event_id is not None:
            keyed[user_id].append((day, event_id, row))
    return {user_id: [row for _, _, row in sorted(items, key=lambda i: i[:2])] for user_id, items in keyed.items()}


def _signup_dates(snap: Snapshot) -> dict[int, date]:
    dates = {}
    for row in snap.records.get("user_signups", []):
        user_id, day = as_int(row.get("user_id")), as_date(row.get("signup_date"))
        if user_id is not None and day is not None:
            dates[user_id] = day
    return dates


def _release_dates(snap: Snapshot, version: str) -> dict[int, date]:
    """feature id -> earliest release date of the given version."""
    dates: dict[int, date] = {}
    for row in snap.records.get("feature_releases", []):
        feature_id, day = as_int(row.get("id")), as_date(row.get("release_date"))
        if feature_id is None or day is None or row.get("version") != version:
            continue
        dates[feature_id] = min(day, dates.get(feature_id, day))
    return dates


@check("E1", "First touch is on or before signup, within the allowed lag", Severity.ERROR)
def first_touch_before_signup(snap: Snapshot, cfg: CheckConfig) -> Finding:
    signups = _signup_dates(snap)
    violations = []
    for n, row in enumerate(snap.records.get("marketing_attribution", []), start=1):
        touched, signed_up = as_date(row.get("first_touch_date")), signups.get(as_int(row.get("user_id")))
        if touched is None or signed_up is None:
            continue
        lag = (signed_up - touched).days
        if lag < 0:
            violations.append(f"marketing_attribution row {n}: first touch {touched} is after signup {signed_up}")
        elif lag > cfg.max_touch_lag_days:
            violations.append(
                f"marketing_attribution row {n}: first touch {touched} is {lag} days before signup {signed_up} "
                f"(max {cfg.max_touch_lag_days})"
            )
    return Finding(violations)


@check("E2", "Conversions and usage do not precede signup or the feature release", Severity.ERROR)
def events_after_signup_and_release(snap: Snapshot, cfg: CheckConfig) -> Finding:
    signups, v1_releases = _signup_dates(snap), _release_dates(snap, "v1.0")
    violations = []
    for n, row in enumerate(snap.records.get("conversions", []), start=1):
        converted, signed_up = as_date(row.get("conversion_date")), signups.get(as_int(row.get("user_id")))
        if converted is not None and signed_up is not None and converted < signed_up:
            violations.append(f"conversions row {n}: conversion {converted} is before signup {signed_up}")
    for n, row in enumerate(snap.records.get("feature_usage_events", []), start=1):
        stamp = as_timestamp(row.get("timestamp"))
        if stamp is None:
            continue
        day, reasons = stamp.date(), []
        signed_up = signups.get(as_int(row.get("user_id")))
        if signed_up is not None and day < signed_up:
            reasons.append(f"before signup {signed_up}")
        released = v1_releases.get(as_int(row.get("feature_id")))
        if released is not None and day < released:
            reasons.append(f"before the feature's v1.0 release {released}")
        if reasons:
            violations.append(f"feature_usage_events row {n}: usage on {day} is {' and '.join(reasons)}")
    return Finding(violations)


@check("E3", "Each user's subscription events follow a valid order", Severity.ERROR)
def subscription_event_order(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = []
    for user_id, chain in sorted(user_event_chains(snap).items()):
        if chain[0].get("event_type") != "subscription_started":
            violations.append(f"user {user_id}: first event is {chain[0].get('event_type')!r}, not subscription_started")
        for earlier, later in zip(chain, chain[1:]):
            if earlier.get("event_type") == "subscription_cancelled":
                violations.append(f"user {user_id}: event {later['event_id']} follows subscription_cancelled")
                break
        for earlier, later in zip(chain, chain[1:]):
            if later["event_id"] < earlier["event_id"]:
                violations.append(
                    f"user {user_id}: event_id {later['event_id']} comes after {earlier['event_id']} in date order"
                )
                break
    return Finding(violations)


@check("E4", "Dates fall inside the data window and releases are ordered", Severity.ERROR)
def dates_in_window(snap: Snapshot, cfg: CheckConfig) -> Finding:
    low, high = cfg.window_start, min(cfg.window_end, cfg.as_of or date.today())
    violations = []

    def judge(source: str, n: int, name: str, day: date | None) -> None:
        if day is not None and not low <= day <= high:
            violations.append(f"{source} row {n}: {name} {day} is outside {low}..{high}")

    for source, fields in DATE_FIELDS.items():
        for n, row in enumerate(snap.records.get(source, []), start=1):
            for name in fields:
                judge(source, n, name, as_date(row.get(name)))
    for n, row in enumerate(snap.records.get("feature_usage_events", []), start=1):
        stamp = as_timestamp(row.get("timestamp"))
        judge("feature_usage_events", n, "timestamp", stamp.date() if stamp else None)

    v1, v2 = _release_dates(snap, "v1.0"), _release_dates(snap, "v2.0")
    for feature_id in sorted(v1.keys() & v2.keys()):
        if v2[feature_id] <= v1[feature_id]:
            violations.append(
                f"feature_releases: id {feature_id} v2.0 ({v2[feature_id]}) is not after v1.0 ({v1[feature_id]})"
            )
    return Finding(violations)
