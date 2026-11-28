"""A1-A5: the files exist and parse, and every record has the contracted shape."""
from __future__ import annotations

from collections.abc import Iterator

from data_checks import contract
from data_checks.config import CheckConfig
from data_checks.model import Finding, Severity
from data_checks.registry import check
from data_checks.snapshot import SOURCE_FILES, Snapshot, as_date, as_int, as_timestamp


def _rows(snap: Snapshot) -> Iterator[tuple[str, int, dict]]:
    """(source, 1-based row number, record) for every source in the contract."""
    for source in contract.FIELDS:
        for n, row in enumerate(snap.records.get(source, []), start=1):
            yield source, n, row


def _kind_ok(kind: str, value: object) -> bool:
    if kind == "int":
        return as_int(value) is not None
    if kind == "date":
        return as_date(value) is not None
    if kind == "timestamp":
        return as_timestamp(value) is not None
    if kind == "bool":
        return isinstance(value, bool)
    return isinstance(value, str) and value != ""


@check("A1", "Files present, non-empty and parseable", Severity.ERROR)
def files_present_and_parseable(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = [f"{name}: file is missing" for name in snap.missing_files]
    for source, errors in snap.parse_errors.items():
        violations += [f"{source}: {error}" for error in errors]
    for source, file_name in SOURCE_FILES.items():
        # a file that did not parse at all is already reported above
        if file_name in snap.missing_files or source in snap.parse_errors:
            continue
        if not snap.records.get(source):
            violations.append(f"{file_name}: file has no records")
    return Finding(violations)


@check("A2", "Records have exactly the contracted fields", Severity.ERROR)
def exact_field_set(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = []
    for source, n, row in _rows(snap):
        expected = set(contract.FIELDS[source])
        missing, extra = sorted(expected - set(row)), sorted(set(row) - expected)
        if missing or extra:
            violations.append(f"{source} row {n}: missing fields {missing}, unexpected fields {extra}")
    return Finding(violations)


@check("A3", "Field values have the contracted kind and format", Severity.ERROR)
def field_kinds(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = []
    for source, n, row in _rows(snap):
        for field, kind in contract.FIELDS[source].items():
            if field in row and row[field] is not None and not _kind_ok(kind, row[field]):
                violations.append(f"{source} row {n}: {field}={row[field]!r} is not a valid {kind}")
    return Finding(violations)


@check("A4", "Nulls only where the contract allows them", Severity.ERROR)
def nulls_only_where_allowed(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = []
    for source, n, row in _rows(snap):
        for field in contract.FIELDS[source]:
            if field not in row or row[field] is not None:
                continue
            allowed_on = contract.NULL_ALLOWED.get((source, field), frozenset())
            event_type = row.get("event_type")
            if not (isinstance(event_type, str) and event_type in allowed_on):
                violations.append(f"{source} row {n}: {field} is null")
    return Finding(violations)


def _domain_violations(source: str, n: int, row: dict) -> Iterator[str]:
    def bad(field: str, allowed: frozenset[str] | set[str]) -> str | None:
        value = row.get(field)
        # only judge present, non-null strings; other shapes are A3/A4's concern
        if isinstance(value, str) and value not in allowed:
            return f"{source} row {n}: {field}={value!r} is not an expected value"
        return None

    domains: list[tuple[str, frozenset[str] | set[str]]] = []
    if source == "user_signups":
        domains = [("company_size", contract.COMPANY_SIZES), ("industry", contract.INDUSTRIES)]
    elif source == "marketing_attribution":
        domains = [("channel", set(contract.CAMPAIGNS_BY_CHANNEL))]
        channel = row.get("channel")
        if isinstance(channel, str) and channel in contract.CAMPAIGNS_BY_CHANNEL:
            domains.append(("campaign", contract.CAMPAIGNS_BY_CHANNEL[channel]))
    elif source == "conversions":
        domains = [("plan", contract.PLANS)]
    elif source == "subscription_events":
        domains = [("plan", contract.PLANS), ("event_type", contract.SUBSCRIPTION_EVENT_TYPES)]
    elif source == "feature_usage_events":
        domains = [("event_type", contract.USAGE_EVENT_TYPES)]
    elif source == "feature_releases":
        domains = [("version", contract.RELEASE_VERSIONS)]
    for field, allowed in domains:
        message = bad(field, allowed)
        if message:
            yield message


@check("A5", "Values are in their expected domains", Severity.ERROR)
def value_domains(snap: Snapshot, cfg: CheckConfig) -> Finding:
    violations = [msg for source, n, row in _rows(snap) for msg in _domain_violations(source, n, row)]
    return Finding(violations)
