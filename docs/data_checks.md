# Raw data consistency checks

## Purpose

`data_checks` is a library of 32 consistency checks over the six raw files in `data/raw`. It reads the raw JSON itself (standard library only, no DuckDB), because the Bronze views in `funnels/sql/01_bronze.sql` turn a renamed key into an all-NULL column and silently drop new keys. A daily cron job or an integration pipeline can call the checks to catch data discrepancies before Silver and Gold are built. The package defines the checks and how to load and evaluate them. It does not run them: there is no CLI, no exit code, no schedule and no notification.

## Check catalogue

Severity is `error` or `warn`. Results are from the committed snapshot, measured on 2026-11-26 with `CheckConfig(as_of=date(2026, 11, 26))`.

| ID | Sev | Rule | Default threshold | Result on 2026-11-26 |
|---|---|---|---|---|
| A1 | error | Every file is present, non-empty and parseable | none | pass |
| A2 | error | Each record has exactly the contracted keys (none missing, none extra) | none | pass |
| A3 | error | Every non-null value has its contracted kind and format | strict `int`, `YYYY-MM-DD`, `YYYY-MM-DD HH:MM:SS`, `bool`, non-empty `str` | pass |
| A4 | error | Nulls appear only where the contract allows them | `previous_plan` and `previous_mrr` on `subscription_started`; `plan` on `subscription_cancelled` | pass |
| A5 | error | Values are in their domains (company size, industry, channel, campaign of its channel, plan, event types, release version) | value lists in `contract.py` | pass |
| B1 | error | `user_id` unique in signups, attribution and conversions; `email` unique in signups | none | pass |
| B2 | error | `subscription_events.event_id` unique | none | pass |
| B3 | error | Releases: `(id, version)` unique and one `name` per `id` | none | pass |
| B4 | warn | No exact duplicate usage events on `(timestamp, user_id, feature_id, event_type)` | none | pass |
| C1 | error | Every `user_id` in attribution, conversions, subscription events and usage exists in signups | none | pass |
| C2 | error | Usage `feature_id` exists in releases and `feature_name` equals that release's name | none | pass |
| C3 | error | Converters are exactly the users with a `subscription_started`, with exactly one each | none | pass |
| D1 | error | `conversions.signup_date` equals the user's signup date | none | pass |
| D2 | error | `days_to_convert` equals `conversion_date - signup_date` | none | pass |
| D3 | error | The user's `subscription_started` has the conversion's date, plan and MRR | none | pass |
| D4 | error | `used_real_time_collab` is true exactly when the user has a real-time-collab usage event ("ever used") | none | pass |
| D5 | warn | Share of converters whose flag is true but who first used real-time collab after converting | max 0.15 | pass, 0.0970 (148 of 1,526) |
| D6 | warn | `_feature_users_metadata.json` agrees with usage (user list, adoption counts, total, percentage); skipped when the file is absent | none | pass |
| E1 | error | `first_touch_date <= signup_date`, with a lag of at most 30 days | `max_touch_lag_days` 30 | pass |
| E2 | error | Conversions and usage do not precede the user's signup; usage does not precede the feature's v1.0 release | none | pass |
| E3 | error | Per user, ordered by `(event_date, event_id)`: starts with `subscription_started`, nothing after `subscription_cancelled`, `event_id` increases | none | pass |
| E4 | error | Every date is inside `[window_start, min(window_end, as_of or today)]`; each v2.0 release is after its v1.0 | 2023-12-01 to 2024-12-31 | pass |
| F1 | error | Each event's `previous_mrr` and `previous_plan` equal the previous event's `mrr` and `plan` | none | pass |
| F2 | error | Event type matches the plan and MRR change (upgrade, downgrade, expansion, contraction, cancellation, start) | none | pass |
| F3 | error | MRR is above 0 on every event except cancellations | none | pass |
| F5 | warn | MRR of every non-cancellation event is inside its plan's band | pro 29 to 1986, enterprise 199 to 9957 | **FAIL, 58 events** (see below) |
| G1 | warn | Row counts of each source are within a tolerance of a stored baseline; skipped without a baseline | tolerance 0.20 | skipped (no baseline) |
| G2 | warn | No run of empty days and no daily spike in the dense sources (`user_signups`, `feature_usage_events`) | gap 2 days, spike 5.0x median | pass |
| G3 | warn | Share of signups with no attribution row is inside a band | 0.03 to 0.07 | pass, 0.0452 (226 of 5,000) |
| G4 | warn | Share of converters with no usage events | max 0.15 | pass, 0.0872 (133 of 1,526) |
| G5 | warn | Share of cancelled users with usage after cancelling | max 0.60 | pass, 0.4545 (115 of 253) |
| G6 | warn | Best channel converts at least as well as every other; worst channels at most as well as the rest; skipped when neither is configured | best `referral`, worst `outbound` and `paid_social` | pass |

**F4 was dropped.** The reviewed check "start MRR plus the sum of MRR changes equals the latest MRR" is implied by F1, because the sum telescopes once each `previous_mrr` equals the prior `mrr`. The ID is not reused, so the catalogue runs F1, F2, F3, F5.

### F5 fails on the committed data

F5 reports 58 events out of its band on the 2026-11-26 snapshot: 55 `seats_expanded` events (39 enterprise, 16 pro) above the band's maximum, and 3 `seats_contracted` events (1 pro above the maximum, 1 pro and 1 enterprise below the minimum). The MRR values seen are 27 to 2,930 for pro and 197 to 15,989 for enterprise. The configured bands fit the MRR at conversion, but seat expansions legitimately push MRR above them. F5 is a `warn`, so it does not fail a run. Whether the bands, the rule or the data should change is an open decision; no threshold has been loosened to hide it.

### Known measurements that look like problems but are by design

| Observation | Why it is not an error |
|---|---|
| 148 of 1,526 converters have `used_real_time_collab` true but first used the feature after converting | The flag means "ever used". D4 locks that meaning in as an error; D5 measures the after-conversion share as a warning. |
| 133 of 1,526 converters have no usage events | Measured by G4 against a maximum share. |
| 115 of 253 cancelled users used the product after cancelling | Measured by G5 against a maximum share. |
| 226 of 5,000 signups are unattributed | Measured by G3 against a band. |
| `feature_usage_events.jsonl` is not sorted by time | No check depends on row order. |

## Configuration

Every threshold lives in one frozen dataclass, `CheckConfig` in `data_checks/config.py`. Override a field per run with `dataclasses.replace(cfg, ...)`. The expected schema and value lists live in `data_checks/contract.py`.

| Field | Default | Used by | Calibrated on the 2024 snapshot |
|---|---|---|---|
| `window_start` | 2023-12-01 | E4 | yes |
| `window_end` | 2024-12-31 | E4 | yes |
| `as_of` | `None` (today) | E4 | no, set it to the run date |
| `max_touch_lag_days` | 30 | E1 | yes |
| `plan_mrr_bands` | pro (29, 1986), enterprise (199, 9957) | F5 | yes, on conversion MRR only (see above) |
| `baseline_row_counts` | `None` | G1 | no, supplied by the runner |
| `row_count_tolerance` | 0.20 | G1 | no, a judgement |
| `dense_sources` | `user_signups`, `feature_usage_events` | G2 | yes |
| `max_gap_days` | 2 | G2 | yes |
| `spike_factor` | 5.0 | G2 | yes (largest daily spike is 2.9x the median) |
| `unattributed_share_band` | (0.03, 0.07) | G3 | yes (0.0452) |
| `max_converters_without_usage_share` | 0.15 | G4 | yes (0.0872) |
| `max_usage_after_cancel_share` | 0.60 | G5 | yes (0.4545) |
| `max_rtc_first_use_after_conversion_share` | 0.15 | D5 | yes (0.0970) |
| `best_channel` | `referral` | G6 | yes, engineered signal (ADR 0004) |
| `worst_channels` | `outbound`, `paid_social` | G6 | yes, engineered signal (ADR 0004) |
| `sample_size` | 5 | all | no |

## Runner contract

A runner is a cron job or a CI step. It is not part of this package. It should:

1. Call `load_snapshot(raw_dir)`. This never raises on bad content: missing files, bad lines and a missing metadata file are recorded on the snapshot. It raises `FileNotFoundError` only when `raw_dir` itself does not exist.
2. Build a `CheckConfig`, setting `as_of` to the run date and `baseline_row_counts` to the stored baseline, if there is one.
3. Call `check.evaluate(snapshot, config)` on each check from `all_checks()`. `evaluate` never raises. It always returns a `CheckResult` with `status` (`pass`, `fail`, `skipped` or `errored`), `violation_count`, a few `samples`, an optional `metric` and a `detail`.
4. Treat the run as **failed** when any `error`-severity result has status `fail` or `errored`. `warn` results and `skipped` are reported but do not fail the run. An `errored` warn check is reported as a problem with the checks themselves.
5. After a successful run, store `row_counts(snapshot)` and pass it as `baseline_row_counts` on the next run, so that G1 compares day to day.

## Adding a check

1. Add a function in the right module under `data_checks/checks/`, decorated with `@check("<ID>", "<title>", Severity.<ERROR|WARN>)`. It takes `(snap, cfg)` and returns a `Finding`. Raise `SkipCheck(reason)` when it cannot apply. A check reports only its own concern: a value that cannot be parsed is A3's or A4's job, so skip it.
2. Add one failing-case test to the matching `data_checks/tests/test_*.py` file, mutating the clean fixture in `fixture_data.py`.
3. Run `python -m pytest data_checks/tests -o addopts="" -q`. `test_all_checks.py` checks the new check on the clean fixture, on garbage and on an empty snapshot. `test_real_data.py` checks it on the committed snapshot and has the list of expected IDs, which you update.
