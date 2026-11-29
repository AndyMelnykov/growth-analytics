"""B1-B4, C1-C3: keys are unique and rows link to the rows they refer to.

A value that cannot be parsed (a null, a wrong type) is A3's or A4's concern, so these
checks skip it instead of reporting it a second time.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from data_checks.config import CheckConfig
from data_checks.model import Finding, Severity
from data_checks.registry import check
from data_checks.snapshot import Snapshot, as_int, as_timestamp


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value != "" else None


def _extra_occurrences(source: str, field: str, keyed_rows: list[tuple[int, object]]) -> list[str]:
    """One violation per occurrence of a key after its first."""
    seen: set[object] = set()
    violations = []
    for n, key in keyed_rows:
        if key in seen:
            violations.append(f"{source} row {n}: duplicate {field} {key!r}")
        seen.add(key)
    return violations


def _keyed(snap: Snapshot, source: str, field: str, parse) -> list[tuple[int, object]]:
    keyed = []
    for n, row in enumerate(snap.records.get(source, []), start=1):
        key = parse(row.get(field))
        if key is not None:
            keyed.append((n, key))
    return keyed


@check("B1", "user_id and email are unique", Severity.ERROR)
def unique_user_keys(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = []
    for source in ("user_signups", "marketing_attribution", "conversions"):
        violations += _extra_occurrences(source, "user_id", _keyed(snap, source, "user_id", as_int))
    violations += _extra_occurrences("user_signups", "email", _keyed(snap, "user_signups", "email", _text))
    return Finding(violations)


@check("B2", "subscription event_id is unique", Severity.ERROR)
def unique_event_ids(snap: Snapshot, cfg: CheckConfig) -> Finding:
    keyed = _keyed(snap, "subscription_events", "event_id", as_int)
    return Finding(_extra_occurrences("subscription_events", "event_id", keyed))


@check("B3", "Each release (id, version) is unique and each id has one name", Severity.ERROR)
def unique_releases(snap: Snapshot, cfg: CheckConfig) -> Finding:
    pairs: list[tuple[int, object]] = []
    names: dict[int, set[str]] = defaultdict(set)
    for n, row in enumerate(snap.records.get("feature_releases", []), start=1):
        feature_id, version, name = as_int(row.get("id")), _text(row.get("version")), _text(row.get("name"))
        if feature_id is not None and version is not None:
            pairs.append((n, (feature_id, version)))
        if feature_id is not None and name is not None:
            names[feature_id].add(name)
    violations = _extra_occurrences("feature_releases", "(id, version)", pairs)
    violations += [
        f"feature_releases: id {feature_id} has several names {sorted(found)}"
        for feature_id, found in sorted(names.items())
        if len(found) > 1
    ]
    return Finding(violations)


@check("B4", "No exact duplicate usage events", Severity.WARN)
def no_duplicate_usage_events(snap: Snapshot, cfg: CheckConfig) -> Finding:
    keyed = []
    for n, row in enumerate(snap.records.get("feature_usage_events", []), start=1):
        key = (
            as_timestamp(row.get("timestamp")),
            as_int(row.get("user_id")),
            as_int(row.get("feature_id")),
            _text(row.get("event_type")),
        )
        if None not in key:
            keyed.append((n, key))
    return Finding(_extra_occurrences("feature_usage_events", "event", keyed))


@check("C1", "Every user_id exists in user_signups", Severity.ERROR)
def no_orphan_users(snap: Snapshot, cfg: CheckConfig) -> Finding:
    known = {as_int(row.get("user_id")) for row in snap.records.get("user_signups", [])}
    violations = []
    for source in ("marketing_attribution", "conversions", "subscription_events", "feature_usage_events"):
        for n, user_id in _keyed(snap, source, "user_id", as_int):
            if user_id not in known:
                violations.append(f"{source} row {n}: user_id {user_id} is not in user_signups")
    return Finding(violations)


@check("C2", "Usage feature_id and feature_name match a release", Severity.ERROR)
def usage_matches_release(snap: Snapshot, cfg: CheckConfig) -> Finding:
    names: dict[int, set[str]] = defaultdict(set)
    for row in snap.records.get("feature_releases", []):
        feature_id, name = as_int(row.get("id")), _text(row.get("name"))
        if feature_id is not None and name is not None:
            names[feature_id].add(name)
    violations = []
    for n, row in enumerate(snap.records.get("feature_usage_events", []), start=1):
        feature_id = as_int(row.get("feature_id"))
        if feature_id is None:
            continue
        if feature_id not in names:
            violations.append(f"feature_usage_events row {n}: feature_id {feature_id} is not in feature_releases")
            continue
        name = _text(row.get("feature_name"))
        if name is not None and name not in names[feature_id]:
            violations.append(
                f"feature_usage_events row {n}: feature_name {name!r} does not match feature_id {feature_id}"
            )
    return Finding(violations)


@check("C3", "Converters are exactly the users with one subscription_started", Severity.ERROR)
def converters_match_subscription_starts(snap: Snapshot, cfg: CheckConfig) -> Finding:
    converters = {as_int(row.get("user_id")) for row in snap.records.get("conversions", [])} - {None}
    starts = Counter(
        as_int(row.get("user_id"))
        for row in snap.records.get("subscription_events", [])
        if row.get("event_type") == "subscription_started"
    )
    starts.pop(None, None)
    violations = []
    for user_id in sorted(converters | set(starts)):
        in_conversions, started = user_id in converters, starts.get(user_id, 0)
        if in_conversions and started == 0:
            violations.append(f"user {user_id}: in conversions but has no subscription_started event")
        elif not in_conversions:
            violations.append(f"user {user_id}: has a subscription_started event but is not in conversions")
        elif started > 1:
            violations.append(f"user {user_id}: has {started} subscription_started events")
    return Finding(violations)
