"""G1-G6: volume and distribution drift. All are warnings.

These measure the data rather than prove it wrong, so each reports its measurement as the
result's metric even when it passes. A measurement whose denominator is 0 raises SkipCheck.
A value that cannot be parsed (A3's concern) is skipped.
"""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import date

from data_checks.config import CheckConfig
from data_checks.model import Finding, Severity, SkipCheck
from data_checks.registry import check
from data_checks.snapshot import Snapshot, as_int, event_date, row_counts

CANCELLED = "subscription_cancelled"

# The date field that places a row of each source on the calendar (G2).
DATE_FIELD = {
    "user_signups": "signup_date",
    "marketing_attribution": "first_touch_date",
    "conversions": "conversion_date",
    "subscription_events": "event_date",
    "feature_usage_events": "timestamp",
    "feature_releases": "release_date",
}


def _user_ids(snap: Snapshot, source: str) -> set[int]:
    ids = (as_int(row.get("user_id")) for row in snap.records.get(source, []))
    return {user_id for user_id in ids if user_id is not None}


@check("G1", "Row counts stay near the previous run's", Severity.WARN)
def row_counts_near_baseline(snap: Snapshot, cfg: CheckConfig) -> Finding:
    if cfg.baseline_row_counts is None:
        raise SkipCheck("no baseline_row_counts")
    counts = row_counts(snap)
    violations, largest = [], None
    for source, base in sorted(cfg.baseline_row_counts.items()):
        if source not in counts or not base:  # no such source, or a baseline of 0
            continue
        change = abs(counts[source] - base) / base
        largest = change if largest is None else max(largest, change)
        if change > cfg.row_count_tolerance:
            violations.append(
                f"{source}: {counts[source]} rows against a baseline of {base} "
                f"({change:.1%} change, tolerance {cfg.row_count_tolerance:.1%})"
            )
    if largest is None:
        raise SkipCheck("baseline has no usable source")
    return Finding(violations, metric=largest)


@check("G2", "No long gaps or sudden spikes in daily volume", Severity.WARN)
def daily_volume_is_steady(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = []
    for source in cfg.dense_sources:
        field_name = DATE_FIELD.get(source)
        if field_name is None:
            continue
        daily = Counter(
            day for row in snap.records.get(source, []) if (day := event_date(row.get(field_name))) is not None
        )
        if not daily:
            continue
        days = sorted(daily)
        for before, after in zip(days, days[1:]):
            empty = (after - before).days - 1
            if empty > cfg.max_gap_days:
                violations.append(
                    f"{source}: {empty} days with no rows between {before} and {after} (maximum {cfg.max_gap_days})"
                )
        median = statistics.median(daily.values())
        for day in days:
            if daily[day] > cfg.spike_factor * median:
                violations.append(
                    f"{source}: {daily[day]} rows on {day}, over {cfg.spike_factor:g}x the median day ({median:g})"
                )
    return Finding(violations)


@check("G3", "Share of signups with no attribution stays in its band", Severity.WARN)
def unattributed_share_in_band(snap: Snapshot, cfg: CheckConfig) -> Finding:
    signups = _user_ids(snap, "user_signups")
    if not signups:
        raise SkipCheck("no signups")
    share = len(signups - _user_ids(snap, "marketing_attribution")) / len(signups)
    low, high = cfg.unattributed_share_band
    violations = [] if low <= share <= high else [f"unattributed share {share:.4f} is outside {low}..{high}"]
    return Finding(violations, metric=share)


@check("G4", "Few converters have no usage events", Severity.WARN)
def converters_without_usage(snap: Snapshot, cfg: CheckConfig) -> Finding:
    converters = _user_ids(snap, "conversions")
    if not converters:
        raise SkipCheck("no converters")
    silent = sorted(converters - _user_ids(snap, "feature_usage_events"))
    share = len(silent) / len(converters)
    violations = [f"user {user_id} converted but has no usage events" for user_id in silent]
    return Finding(violations if share > cfg.max_converters_without_usage_share else [], metric=share)


@check("G5", "Few cancelled users keep using the product", Severity.WARN)
def usage_after_cancellation(snap: Snapshot, cfg: CheckConfig) -> Finding:
    cancelled: dict[int, date] = {}
    for row in snap.records.get("subscription_events", []):
        user_id, day = as_int(row.get("user_id")), event_date(row.get("event_date"))
        if user_id is not None and day is not None and row.get("event_type") == CANCELLED:
            cancelled[user_id] = min(day, cancelled.get(user_id, day))
    if not cancelled:
        raise SkipCheck("no cancelled users")
    last_use: dict[int, date] = {}
    for row in snap.records.get("feature_usage_events", []):
        user_id, day = as_int(row.get("user_id")), event_date(row.get("timestamp"))
        if user_id in cancelled and day is not None:
            last_use[user_id] = max(day, last_use.get(user_id, day))
    returned = sorted(user_id for user_id, day in last_use.items() if day > cancelled[user_id])
    share = len(returned) / len(cancelled)
    violations = [
        f"user {user_id} used the product on {last_use[user_id]}, after cancelling on {cancelled[user_id]}"
        for user_id in returned
    ]
    return Finding(violations if share > cfg.max_usage_after_cancel_share else [], metric=share)


def _conversion_rates(snap: Snapshot) -> dict[str, float]:
    """Converters / signups per channel, over signups that have an attribution row."""
    signups, converters = _user_ids(snap, "user_signups"), _user_ids(snap, "conversions")
    channel_of: dict[int, str] = {}
    for row in snap.records.get("marketing_attribution", []):
        user_id, channel = as_int(row.get("user_id")), row.get("channel")
        if user_id in signups and isinstance(channel, str) and channel != "":
            channel_of.setdefault(user_id, channel)
    totals: dict[str, int] = defaultdict(int)
    converted: dict[str, int] = defaultdict(int)
    for user_id, channel in channel_of.items():
        totals[channel] += 1
        converted[channel] += user_id in converters
    return {channel: converted[channel] / total for channel, total in totals.items()}


@check("G6", "Best and worst channels convert as engineered", Severity.WARN)
def channel_signal_direction(snap: Snapshot, cfg: CheckConfig) -> Finding:
    if cfg.best_channel is None and cfg.worst_channels is None:
        raise SkipCheck("no best_channel or worst_channels configured")
    rates = _conversion_rates(snap)
    worst = tuple(cfg.worst_channels or ())
    named = ([cfg.best_channel] if cfg.best_channel is not None else []) + list(worst)
    missing = [channel for channel in named if channel not in rates]
    if missing:
        raise SkipCheck(f"no signups for channel {', '.join(missing)}")
    violations = []
    if cfg.best_channel is not None:
        best_rate = rates[cfg.best_channel]
        for channel, rate in sorted(rates.items()):
            if channel != cfg.best_channel and rate > best_rate:
                violations.append(f"{channel} converts at {rate:.4f}, above best channel {cfg.best_channel} ({best_rate:.4f})")
    for channel in worst:
        for other, rate in sorted(rates.items()):
            if other not in worst and rates[channel] > rate:
                violations.append(f"worst channel {channel} converts at {rates[channel]:.4f}, above {other} ({rate:.4f})")
    return Finding(violations)
