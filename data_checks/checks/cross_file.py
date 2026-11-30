"""D1-D6: fields that are copied or derived across files agree with their source.

"RTC" is the feature named real_time_collab in the releases file. A value that cannot be
parsed (a null, a wrong type) is A3's or A4's concern, so these checks skip it.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date

from data_checks.config import CheckConfig
from data_checks.model import Finding, Severity, SkipCheck
from data_checks.registry import check
from data_checks.snapshot import Snapshot, as_date, as_int, as_timestamp

RTC_NAME = "real_time_collab"


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value != "" else None


def _release_names(snap: Snapshot) -> dict[int, set[str]]:
    names: dict[int, set[str]] = defaultdict(set)
    for row in snap.records.get("feature_releases", []):
        feature_id, name = as_int(row.get("id")), _text(row.get("name"))
        if feature_id is not None and name is not None:
            names[feature_id].add(name)
    return names


def _rtc_ids(snap: Snapshot) -> set[int]:
    return {feature_id for feature_id, names in _release_names(snap).items() if RTC_NAME in names}


def _rtc_first_use(snap: Snapshot, rtc_ids: set[int]) -> dict[int, date]:
    """user_id -> date of the user's earliest RTC usage event."""
    first: dict[int, date] = {}
    for row in snap.records.get("feature_usage_events", []):
        user_id, feature_id = as_int(row.get("user_id")), as_int(row.get("feature_id"))
        stamp = as_timestamp(row.get("timestamp"))
        if user_id is None or stamp is None or feature_id not in rtc_ids:
            continue
        day = stamp.date()
        if user_id not in first or day < first[user_id]:
            first[user_id] = day
    return first


def _require_rtc(snap: Snapshot) -> set[int]:
    rtc_ids = _rtc_ids(snap)
    if not rtc_ids:
        raise SkipCheck(f"{RTC_NAME} is not in feature_releases")
    return rtc_ids


@check("D1", "conversions.signup_date matches user_signups", Severity.ERROR)
def conversion_signup_date_matches(snap: Snapshot, cfg: CheckConfig) -> Finding:
    signup_dates = {
        as_int(row.get("user_id")): as_date(row.get("signup_date")) for row in snap.records.get("user_signups", [])
    }
    violations = []
    for n, row in enumerate(snap.records.get("conversions", []), start=1):
        user_id, copied = as_int(row.get("user_id")), as_date(row.get("signup_date"))
        source = signup_dates.get(user_id)
        if copied is not None and source is not None and copied != source:
            violations.append(
                f"conversions row {n}: signup_date {copied} but user_signups has {source} for user {user_id}"
            )
    return Finding(violations)


@check("D2", "days_to_convert equals conversion_date minus signup_date", Severity.ERROR)
def days_to_convert_matches_dates(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = []
    for n, row in enumerate(snap.records.get("conversions", []), start=1):
        days = as_int(row.get("days_to_convert"))
        converted, signed_up = as_date(row.get("conversion_date")), as_date(row.get("signup_date"))
        if days is None or converted is None or signed_up is None:
            continue
        if days != (converted - signed_up).days:
            violations.append(
                f"conversions row {n}: days_to_convert {days} but the dates are {(converted - signed_up).days} days apart"
            )
    return Finding(violations)


@check("D3", "Conversion matches the user's subscription_started event", Severity.ERROR)
def conversion_matches_subscription_start(snap: Snapshot, cfg: CheckConfig) -> Finding:
    starts: dict[int, list[dict]] = defaultdict(list)
    for row in snap.records.get("subscription_events", []):
        user_id = as_int(row.get("user_id"))
        if user_id is not None and row.get("event_type") == "subscription_started":
            starts[user_id].append(row)
    violations = []
    for n, row in enumerate(snap.records.get("conversions", []), start=1):
        user_id = as_int(row.get("user_id"))
        if user_id not in starts:  # a missing start is C3's concern
            continue
        # With several starts C3 reports it; compare against the earliest so one bad row is one violation.
        start = min(starts[user_id], key=lambda e: (as_date(e.get("event_date")) or date.max, as_int(e.get("event_id")) or 0))
        differences = []
        converted, started = as_date(row.get("conversion_date")), as_date(start.get("event_date"))
        if converted is not None and started is not None and converted != started:
            differences.append(f"conversion_date {converted} vs event_date {started}")
        plan, started_plan = _text(row.get("plan")), _text(start.get("plan"))
        if plan is not None and started_plan is not None and plan != started_plan:
            differences.append(f"plan {plan} vs {started_plan}")
        mrr, started_mrr = as_int(row.get("mrr")), as_int(start.get("mrr"))
        if mrr is not None and started_mrr is not None and mrr != started_mrr:
            differences.append(f"mrr {mrr} vs {started_mrr}")
        if differences:
            violations.append(
                f"conversions row {n}: user {user_id} differs from subscription_started ({'; '.join(differences)})"
            )
    return Finding(violations)


@check("D4", "used_real_time_collab equals having an RTC usage event", Severity.ERROR)
def rtc_flag_matches_usage(snap: Snapshot, cfg: CheckConfig) -> Finding:
    first_use = _rtc_first_use(snap, _require_rtc(snap))
    violations = []
    for n, row in enumerate(snap.records.get("conversions", []), start=1):
        user_id, flag = as_int(row.get("user_id")), row.get("used_real_time_collab")
        if user_id is None or not isinstance(flag, bool):
            continue
        if flag != (user_id in first_use):
            violations.append(
                f"conversions row {n}: used_real_time_collab is {flag} but user {user_id} "
                f"{'has' if user_id in first_use else 'has no'} RTC usage events"
            )
    return Finding(violations)


@check("D5", "Few converters first used RTC after converting", Severity.WARN)
def rtc_flag_set_by_post_conversion_use(snap: Snapshot, cfg: CheckConfig) -> Finding:
    first_use = _rtc_first_use(snap, _require_rtc(snap))
    converters, late = 0, []
    for n, row in enumerate(snap.records.get("conversions", []), start=1):
        user_id = as_int(row.get("user_id"))
        if user_id is None:
            continue
        converters += 1
        converted = as_date(row.get("conversion_date"))
        if row.get("used_real_time_collab") is True and converted is not None and user_id in first_use:
            if first_use[user_id] > converted:
                late.append(
                    f"conversions row {n}: user {user_id} first used RTC on {first_use[user_id]}, after converting on {converted}"
                )
    if converters == 0:
        raise SkipCheck("no converters")
    share = len(late) / converters
    return Finding(late if share > cfg.max_rtc_first_use_after_conversion_share else [], metric=share)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _metadata_is_well_formed(meta: object) -> bool:
    if not isinstance(meta, dict):
        return False
    users, adoption = meta.get("users_with_real_time_collab"), meta.get("per_feature_adoption")
    return (
        isinstance(users, list)
        and all(as_int(u) is not None for u in users)
        and _is_number(meta.get("percentage"))
        and as_int(meta.get("total_users")) is not None
        and isinstance(adoption, dict)
        and all(isinstance(k, str) and as_int(v) is not None for k, v in adoption.items())
    )


@check("D6", "_feature_users_metadata.json agrees with usage", Severity.WARN)
def metadata_matches_usage(snap: Snapshot, cfg: CheckConfig) -> Finding:
    meta = snap.metadata
    if meta is None:
        raise SkipCheck("no _feature_users_metadata.json")
    if not _metadata_is_well_formed(meta):
        return Finding(["metadata: missing or wrongly typed fields"])
    names = _release_names(snap)
    users_by_name: dict[str, set[int]] = defaultdict(set)
    for row in snap.records.get("feature_usage_events", []):
        user_id, feature_id = as_int(row.get("user_id")), as_int(row.get("feature_id"))
        if user_id is None:
            continue
        for name in names.get(feature_id, ()):
            users_by_name[name].add(user_id)

    violations = []
    listed = set(meta["users_with_real_time_collab"])
    actual = users_by_name.get(RTC_NAME, set())
    if listed != actual:
        violations.append(
            f"metadata: users_with_real_time_collab has {len(listed)} users but usage has {len(actual)} "
            f"(only in metadata: {sorted(listed - actual)[:5]}, only in usage: {sorted(actual - listed)[:5]})"
        )
    adoption = meta["per_feature_adoption"]
    release_names = {name for found in names.values() for name in found}
    if set(adoption) != release_names:
        violations.append(
            f"metadata: per_feature_adoption features {sorted(adoption)} differ from releases {sorted(release_names)}"
        )
    for name in sorted(set(adoption) & release_names):
        if adoption[name] != len(users_by_name.get(name, set())):
            violations.append(
                f"metadata: per_feature_adoption[{name}] is {adoption[name]} but {len(users_by_name.get(name, set()))} users used it"
            )
    total = len(snap.records.get("user_signups", []))
    if meta["total_users"] != total:
        violations.append(f"metadata: total_users is {meta['total_users']} but user_signups has {total} rows")
    if meta["total_users"] > 0:
        expected = round(len(listed) / meta["total_users"], 4)
        if not math.isclose(meta["percentage"], expected, abs_tol=1e-9):
            violations.append(f"metadata: percentage is {meta['percentage']} but the list implies {expected}")
    return Finding(violations)
