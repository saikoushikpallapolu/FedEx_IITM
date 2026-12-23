"""Input normalization, named thresholds, and strict validation helpers.

Centralizes:
1. All numeric thresholds as named constants (single source of truth).
2. Generic field-name alias resolution (NOT tied to any incident ID, provider,
   resource name, table name, or expected answer).
3. Strict type/sanity guards: rejects `bool` as numeric, `NaN`, `inf`, negative
   values, non-numeric strings, zero/negative baselines, and absurd magnitudes.
4. Shared evidence-observation helpers reused by both `hypotheses.py` and
   `analyzer.py` so hypothesis selection and prediction evaluation cannot disagree.

Workflow compatibility shapes documented here:
- `get_peer_consumer_health`: supports both detailed `peers[]`/`consumers[]` lists
  AND Relay workflow's aggregate `affected_peers` (with optional `total_peers`).
  - `affected_peers > 0` -> peer consumers are impacted (`"affected_error"` unless
    peer status/codes explicitly specify 429 or auth).
  - `affected_peers == 0`: if `total_peers` is present and `== 0`, returns
    `"unknown"` (no peers checked); otherwise returns `"healthy"` (zero affected
    among checked peers).
  - Missing, bool, negative, NaN, or wrong-type `affected_peers` -> `"unknown"`.
- `get_provider_health`: supports both `provider_status`/`status` strings AND
  Relay workflow's `total_probes` / `failed_probes` probe counts.
  - `total_probes == 0` -> `"unknown"` (no probes executed).
  - `failed_probes > total_probes` -> `"unknown"` (inconsistent probe counts).
  - `failed_probes > 0` (with `total_probes >= failed_probes`) -> `"degraded"`.
  - `failed_probes == 0` (with `total_probes > 0`) -> `"healthy"`.
"""

from __future__ import annotations

import math
from typing import Any

from .contracts_stub import Evidence

# ---------------------------------------------------------------------------
# Named threshold constants (single source of truth)
# ---------------------------------------------------------------------------

REQUEST_RATE_SPIKE_RATIO: float = 1.2
RETRY_AMPLIFICATION_RATIO_THRESHOLD: float = 1.5
RETRIES_PER_REQUEST_THRESHOLD: float = 1.5
RETRY_RATIO_THRESHOLD: float = 0.3
LATENCY_SPIKE_RATIO: float = 1.5
PEER_ERROR_RATE_THRESHOLD: float = 0.05
PEER_TIMEOUT_RATE_THRESHOLD: float = 0.05
MAX_REASONABLE_VALUE: float = 1e12

HTTP_429_CODES: tuple[int, ...] = (429,)
HTTP_AUTH_CODES: tuple[int, ...] = (401, 403)
HTTP_5XX_CODES: tuple[int, ...] = (500, 502, 503, 504)
KNOWN_API_FAULT_CODES: frozenset[int] = frozenset(
    (*HTTP_429_CODES, *HTTP_AUTH_CODES, *HTTP_5XX_CODES)
)
MIN_HTTP_STATUS: int = 100
MAX_HTTP_STATUS: int = 599

# ---------------------------------------------------------------------------
# Generic alias tuples (no incident IDs, providers, tables, or answers)
# ---------------------------------------------------------------------------

STATUS_CODE_KEYS: tuple[str, ...] = ("status_code", "http_status", "http_status_code", "code")
STATUS_COUNTS_KEYS: tuple[str, ...] = (
    "status_counts",
    "status_codes",
    "http_status_counts",
    "code_counts",
    "response_codes",
)
SAMPLE_LIST_KEYS: tuple[str, ...] = ("samples", "responses", "records", "events")

RATE_KEYS: tuple[str, ...] = (
    "request_rate",
    "outbound_rps",
    "rps",
    "qps",
    "req_per_sec",
    "requests_per_sec",
    "requests_per_min",
    "outbound_rate",
    "throughput",
)
BASELINE_RATE_KEYS: tuple[str, ...] = (
    "baseline_request_rate",
    "baseline_rps",
    "baseline_qps",
    "baseline_rate",
    "baseline_requests_per_min",
    "prior_request_rate",
    "expected_rps",
    "baseline",
)
RATE_RATIO_KEYS: tuple[str, ...] = (
    "request_rate_ratio",
    "traffic_ratio",
    "rate_ratio",
    "rps_ratio",
)

PREV_QUOTA_KEYS: tuple[str, ...] = (
    "previous_quota",
    "quota_before",
    "prior_quota",
    "old_quota",
    "previous_limit",
    "old_limit",
    "limit_before",
)
CURR_QUOTA_KEYS: tuple[str, ...] = (
    "current_quota",
    "quota_after",
    "new_quota",
    "quota",
    "current_limit",
    "limit_after",
    "limit",
    "max_requests",
    "rate_limit",
)

LATENCY_KEYS: tuple[str, ...] = (
    "latency_p95_ms",
    "p95_latency_ms",
    "p95_ms",
    "latency_p99_ms",
    "p99_latency_ms",
    "p99_ms",
    "latency_ms",
    "avg_latency_ms",
    "response_time_ms",
    "duration_ms",
)
BASELINE_LATENCY_KEYS: tuple[str, ...] = (
    "baseline_latency_p95_ms",
    "baseline_p95_ms",
    "baseline_p99_ms",
    "baseline_latency_ms",
    "baseline_response_time_ms",
    "baseline_duration_ms",
    "prior_latency_ms",
)

TIMEOUT_RATE_KEYS: tuple[str, ...] = ("timeout_rate", "timeout_ratio", "timeouts_rate")
TIMEOUT_COUNT_KEYS: tuple[str, ...] = ("timeouts", "timeout_count", "num_timeouts", "timed_out_count")

RETRY_AMP_KEYS: tuple[str, ...] = (
    "retry_amplification_ratio",
    "amplification_ratio",
    "retry_multiplier",
)
RETRIES_PER_REQ_KEYS: tuple[str, ...] = ("retries_per_request", "avg_retries", "mean_retries")
RETRY_RATIO_KEYS: tuple[str, ...] = ("retry_ratio", "retry_rate")

PEER_LIST_KEYS: tuple[str, ...] = ("peers", "consumers", "peer_consumers")
AFFECTED_PEERS_KEYS: tuple[str, ...] = ("affected_peers", "failing_peers", "impacted_peers")
TOTAL_PEERS_KEYS: tuple[str, ...] = ("total_peers", "peer_count", "checked_peers")

PROVIDER_STATUS_KEYS: tuple[str, ...] = (
    "provider_status",
    "service_status",
    "upstream_status",
    "status",
)
TOTAL_PROBES_KEYS: tuple[str, ...] = ("total_probes", "probe_count", "checks_total")
FAILED_PROBES_KEYS: tuple[str, ...] = ("failed_probes", "probes_failed", "checks_failed")

NETWORK_BOOL_KEYS: tuple[str, ...] = (
    "dns_error",
    "connection_refused",
    "tls_error",
    "ssl_error",
    "network_error",
    "connect_error",
)
ERROR_TYPE_KEYS: tuple[str, ...] = ("error_type", "error_kind", "failure_type", "exception_type")
ERROR_LIST_KEYS: tuple[str, ...] = ("errors", "error_messages", "messages")
CHANGE_LIST_KEYS: tuple[str, ...] = ("changes", "deployments", "releases")
DEPLOY_ID_KEYS: tuple[str, ...] = ("deployment_id", "release_id", "recent_deployment")
AUTH_DETAIL_BOOL_KEYS: tuple[str, ...] = (
    "credential_expired",
    "permission_changed",
    "token_revoked",
    "iam_mismatch",
)

NETWORK_ERROR_MARKERS: tuple[str, ...] = (
    "dns",
    "nxdomain",
    "name resolution",
    "name or service not known",
    "gaierror",
    "connection refused",
    "econnrefused",
    "econnreset",
    "unreachable",
    "tls",
    "ssl",
    "certificate",
    "connect_timeout",
    "network_error",
)

DEGRADED_STATUS_VALUES: frozenset[str] = frozenset(
    {"degraded", "outage", "down", "incident", "partial_outage", "major_outage", "failing", "unhealthy", "error"}
)
HEALTHY_STATUS_VALUES: frozenset[str] = frozenset({"healthy", "operational", "ok", "normal"})
UNRELATED_CHANGE_SCOPES: frozenset[str] = frozenset({"ui_only", "dashboard_styling", "docs", "unrelated"})

# ---------------------------------------------------------------------------
# Strict primitive parsers (reject bool-as-number, NaN, inf, negative, huge)
# ---------------------------------------------------------------------------


def _first_present(mapping: dict[str, Any], keys: tuple[str, ...]) -> tuple[str | None, Any]:
    """Return `(matched_key, value)` for the first key present in `mapping`."""
    for key in keys:
        if key in mapping:
            return key, mapping[key]
    return None, None


def parse_strict_bool(value: Any) -> tuple[bool | None, str | None]:
    """Accept only literal `bool` values; reject strings, ints, and None."""
    if value is None:
        return None, "value is null"
    if isinstance(value, bool):
        return value, None
    return None, f"expected bool, got {type(value).__name__}"


def parse_non_negative_number(value: Any, *, field_name: str = "value") -> tuple[float | None, str | None]:
    """Parse a finite non-negative number while rejecting bool, NaN, inf, and huge values."""
    if value is None:
        return None, f"{field_name} is null"
    if isinstance(value, bool):
        return None, f"{field_name} is bool (rejected as numeric)"
    if not isinstance(value, (int, float)):
        return None, f"{field_name} has non-numeric type {type(value).__name__}"
    num = float(value)
    if math.isnan(num) or math.isinf(num):
        return None, f"{field_name} is non-finite ({value})"
    if num < 0:
        return None, f"{field_name} is negative ({value})"
    if num > MAX_REASONABLE_VALUE:
        return None, f"{field_name} exceeds sanity bound ({value})"
    return num, None


def parse_positive_number(value: Any, *, field_name: str = "value") -> tuple[float | None, str | None]:
    """Parse a finite strictly positive number (> 0)."""
    num, err = parse_non_negative_number(value, field_name=field_name)
    if err is not None or num is None:
        return None, err
    if num == 0:
        return None, f"{field_name} is zero (cannot compare/divide against zero)"
    return num, None


def parse_non_negative_int(value: Any, *, field_name: str = "value") -> tuple[int | None, str | None]:
    """Parse a finite non-negative integer while rejecting bool, NaN, inf, and fractions."""
    num, err = parse_non_negative_number(value, field_name=field_name)
    if err is not None or num is None:
        return None, err
    if not num.is_integer():
        return None, f"{field_name} is non-integer ({value})"
    return int(num), None


def parse_status_code(value: Any) -> int | None:
    """Parse a valid HTTP status code (100..599). Rejects bool, NaN, negative, garbage."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if MIN_HTTP_STATUS <= value <= MAX_HTTP_STATUS else None
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value) or not value.is_integer():
            return None
        code = int(value)
        return code if MIN_HTTP_STATUS <= code <= MAX_HTTP_STATUS else None
    if isinstance(value, str) and value.strip().isdigit():
        code = int(value.strip())
        return code if MIN_HTTP_STATUS <= code <= MAX_HTTP_STATUS else None
    return None


def extract_clock_uncertainty_ms(provenance: dict[str, Any] | None) -> float:
    """Safely extract non-negative finite `clock_uncertainty_ms` (defaults to 0.0)."""
    if not isinstance(provenance, dict):
        return 0.0
    val, _ = parse_non_negative_number(provenance.get("clock_uncertainty_ms"), field_name="clock_uncertainty_ms")
    return val if val is not None else 0.0


# ---------------------------------------------------------------------------
# Status code & HTTP observation extraction
# ---------------------------------------------------------------------------


def _extract_status_counts_from_dict(data: dict[str, Any]) -> tuple[dict[int, int] | None, list[str]]:
    """Extract normalized `{status_code_int: non_negative_count}` from aliases."""
    key, raw = _first_present(data, STATUS_COUNTS_KEYS)
    if key is None:
        return None, []
    if not isinstance(raw, dict):
        return None, [f"{key} has invalid type {type(raw).__name__}"]
    parsed: dict[int, int] = {}
    errors: list[str] = []
    for k, v in raw.items():
        code = parse_status_code(k)
        if code is None:
            errors.append(f"{key} contains invalid status key {k!r}")
            continue
        count, err = parse_non_negative_int(v, field_name=f"{key}[{k!r}]")
        if err is not None or count is None:
            errors.append(err or f"{key}[{k!r}] invalid")
            continue
        parsed[code] = count
    if not parsed and errors:
        return None, errors
    if not parsed and not raw:
        return None, [f"{key} is empty"]
    return parsed, errors


def _extract_sample_codes(data: dict[str, Any]) -> tuple[list[int] | None, list[str]]:
    """Extract valid HTTP status codes from sample/response lists."""
    key, raw = _first_present(data, SAMPLE_LIST_KEYS)
    if key is None:
        return None, []
    if not isinstance(raw, list):
        return None, [f"{key} has invalid type {type(raw).__name__}"]
    if not raw:
        return None, [f"{key} is empty"]
    codes: list[int] = []
    errors: list[str] = []
    for idx, item in enumerate(raw):
        if not isinstance(item, dict):
            errors.append(f"{key}[{idx}] is not a dict")
            continue
        ck, cv = _first_present(item, STATUS_CODE_KEYS)
        if ck is None:
            errors.append(f"{key}[{idx}] missing status code")
            continue
        code = parse_status_code(cv)
        if code is None:
            errors.append(f"{key}[{idx}].{ck} invalid ({cv!r})")
            continue
        codes.append(code)
    if not codes:
        return None, errors or [f"{key} contains no valid status codes"]
    return codes, errors


def inspect_single_record_statuses(data: dict[str, Any]) -> tuple[bool, set[int], list[str]]:
    """Inspect one payload dict for valid HTTP status coverage.

    Returns `(has_valid_coverage, positively_observed_codes, issues)`.
    A status code with count > 0 in `status_counts` or appearing directly/in samples
    is considered positively observed.
    """
    if not isinstance(data, dict):
        return False, set(), [f"payload has invalid type {type(data).__name__}"]

    positive: set[int] = set()
    issues: list[str] = []
    has_coverage = False

    counts, count_issues = _extract_status_counts_from_dict(data)
    issues.extend(count_issues)
    if counts is not None:
        has_coverage = True
        for code, cnt in counts.items():
            if cnt > 0:
                positive.add(code)

    ck, cv = _first_present(data, STATUS_CODE_KEYS)
    if ck is not None:
        code = parse_status_code(cv)
        if code is None:
            issues.append(f"{ck} invalid ({cv!r})")
        else:
            has_coverage = True
            positive.add(code)

    sample_codes, sample_issues = _extract_sample_codes(data)
    issues.extend(sample_issues)
    if sample_codes is not None:
        has_coverage = True
        positive.update(sample_codes)

    return has_coverage, positive, issues


def inspect_status_codes_present(evs: list[Evidence]) -> set[int]:
    """Return all valid HTTP status codes positively observed across `evs`."""
    codes: set[int] = set()
    for ev in evs:
        _, pos, _ = inspect_single_record_statuses(ev.redacted_value)
        codes.update(pos)
    return codes


def inspect_status_observations(
    evs: list[Evidence],
    target_codes: tuple[int, ...],
    *,
    boolean_keys: tuple[str, ...] = (),
) -> tuple[bool | None, list[str], str | None]:
    """Determine whether any `target_codes` (or explicit `boolean_keys`) occurred.

    Returns:
      - `(True, hit_ids, None)` if positively observed
      - `(False, covered_ids, None)` ONLY when valid status coverage exists with zero
        unresolved parse errors and none of `target_codes` / `True` flags appeared
      - `(None, ev_ids, reason)` when fields are missing, renamed, null, bool-as-number,
        NaN, negative, empty, or wrong type
    """
    target_set = set(target_codes)
    hit_ids: list[str] = []
    covered_ids: list[str] = []
    all_issues: list[str] = []
    explicit_false_seen = False

    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}
        has_cov, pos, issues = inspect_single_record_statuses(d)
        all_issues.extend(issues)
        if has_cov:
            covered_ids.append(ev.id)
        if pos & target_set:
            hit_ids.append(ev.id)

        for bkey in boolean_keys:
            if bkey in d:
                bval, berr = parse_strict_bool(d[bkey])
                if berr is not None:
                    all_issues.append(f"{bkey}: {berr}")
                elif bval is True:
                    hit_ids.append(ev.id)
                elif bval is False:
                    explicit_false_seen = True

    if hit_ids:
        return True, list(dict.fromkeys(hit_ids)), None
    if covered_ids and not all_issues:
        return False, list(dict.fromkeys(covered_ids)), None
    if explicit_false_seen and not all_issues:
        return False, [e.id for e in evs], None
    reason = "; ".join(dict.fromkeys(all_issues)) if all_issues else "missing HTTP status coverage fields"
    return None, [e.id for e in evs], reason


# ---------------------------------------------------------------------------
# Domain-specific tolerant evaluators (strict UNKNOWN on invalid/missing data)
# ---------------------------------------------------------------------------


def inspect_quota_change(evs: list[Evidence]) -> tuple[bool | None, list[str], str | None]:
    """Evaluate quota reduction from `get_quota_history` evidence."""
    ids = [e.id for e in evs]
    if not evs:
        return None, [], "quota_history unavailable"

    issues: list[str] = []
    result: bool | None = None

    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}
        if "quota_reduced" in d:
            bval, berr = parse_strict_bool(d["quota_reduced"])
            if berr is not None:
                issues.append(f"quota_reduced: {berr}")
                continue
            result = bval
            continue

        pk, pv = _first_present(d, PREV_QUOTA_KEYS)
        ck, cv = _first_present(d, CURR_QUOTA_KEYS)
        if pk is not None and ck is not None:
            prev_num, perr = parse_non_negative_number(pv, field_name=pk)
            curr_num, cerr = parse_non_negative_number(cv, field_name=ck)
            if perr or cerr or prev_num is None or curr_num is None:
                issues.extend(x for x in (perr, cerr) if x)
                continue
            result = curr_num < prev_num
        elif pk is not None or ck is not None:
            issues.append("incomplete quota pair (need both previous and current quota)")
        else:
            issues.append("missing quota comparison fields")

    if result is not None:
        return result, ids, None
    return None, ids, "; ".join(dict.fromkeys(issues)) or "incomplete quota payload"


def inspect_request_rate_increase(evs: list[Evidence]) -> tuple[bool | None, list[str], str | None]:
    """Evaluate whether outbound request rate exceeded baseline by > REQUEST_RATE_SPIKE_RATIO."""
    ids = [e.id for e in evs]
    if not evs:
        return None, [], "request-rate evidence unavailable"

    issues: list[str] = []
    result: bool | None = None

    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}
        if "request_rate_increased" in d:
            bval, berr = parse_strict_bool(d["request_rate_increased"])
            if berr is not None:
                issues.append(f"request_rate_increased: {berr}")
            else:
                result = bval
                continue

        rk, rv = _first_present(d, RATE_RATIO_KEYS)
        if rk is not None:
            ratio, rerr = parse_non_negative_number(rv, field_name=rk)
            if rerr is not None or ratio is None:
                issues.append(rerr or f"{rk} invalid")
            else:
                result = ratio > REQUEST_RATE_SPIKE_RATIO
                continue

        cur_k, cur_v = _first_present(d, RATE_KEYS)
        base_k, base_v = _first_present(d, BASELINE_RATE_KEYS)
        if cur_k is not None and base_k is not None:
            cur_num, cerr = parse_non_negative_number(cur_v, field_name=cur_k)
            base_num, berr = parse_positive_number(base_v, field_name=base_k)
            if cerr or berr or cur_num is None or base_num is None:
                issues.extend(x for x in (cerr, berr) if x)
            else:
                result = cur_num > base_num * REQUEST_RATE_SPIKE_RATIO
        elif cur_k is not None or base_k is not None:
            issues.append("incomplete request-rate pair (need both current rate and positive baseline)")

    if result is not None:
        return result, ids, None
    return None, ids, "; ".join(dict.fromkeys(issues)) or "missing request-rate and baseline fields"


def inspect_retry_amplification(evs: list[Evidence]) -> tuple[bool | None, list[str], str | None]:
    """Evaluate retry amplification from retry history evidence."""
    ids = [e.id for e in evs]
    if not evs:
        return None, [], "retry history unavailable"

    issues: list[str] = []
    result: bool | None = None

    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}
        if "retry_storm" in d:
            bval, berr = parse_strict_bool(d["retry_storm"])
            if berr is not None:
                issues.append(f"retry_storm: {berr}")
            else:
                result = bval
                continue

        ak, av = _first_present(d, RETRY_AMP_KEYS)
        if ak is not None:
            amp, aerr = parse_non_negative_number(av, field_name=ak)
            if aerr is not None or amp is None:
                issues.append(aerr or f"{ak} invalid")
            else:
                result = amp > RETRY_AMPLIFICATION_RATIO_THRESHOLD
                continue

        rpk, rpv = _first_present(d, RETRIES_PER_REQ_KEYS)
        if rpk is not None:
            rpr, rperr = parse_non_negative_number(rpv, field_name=rpk)
            if rperr is not None or rpr is None:
                issues.append(rperr or f"{rpk} invalid")
            else:
                result = rpr > RETRIES_PER_REQUEST_THRESHOLD
                continue

        rrk, rrv = _first_present(d, RETRY_RATIO_KEYS)
        if rrk is not None:
            rr, rrerr = parse_non_negative_number(rrv, field_name=rrk)
            if rrerr is not None or rr is None:
                issues.append(rrerr or f"{rrk} invalid")
            else:
                result = rr > RETRY_RATIO_THRESHOLD
                continue

        if "backoff_misconfigured" in d:
            bval, berr = parse_strict_bool(d["backoff_misconfigured"])
            if berr is not None:
                issues.append(f"backoff_misconfigured: {berr}")
            elif bval is True:
                result = True

    if result is not None:
        return result, ids, None
    return None, ids, "; ".join(dict.fromkeys(issues)) or "incomplete retry telemetry"


def inspect_timeout_observation(evs: list[Evidence]) -> tuple[bool | None, list[str], str | None]:
    """Evaluate timeout occurrence strictly; missing/invalid fields return UNKNOWN."""
    ids = [e.id for e in evs]
    if not evs:
        return None, [], "timeout evidence unavailable"

    hit_ids: list[str] = []
    valid_ids: list[str] = []
    issues: list[str] = []

    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}
        found_valid = False

        trk, trv = _first_present(d, TIMEOUT_RATE_KEYS)
        if trk is not None:
            rate, rerr = parse_non_negative_number(trv, field_name=trk)
            if rerr is not None or rate is None:
                issues.append(rerr or f"{trk} invalid")
            else:
                found_valid = True
                if rate > 0:
                    hit_ids.append(ev.id)

        tck, tcv = _first_present(d, TIMEOUT_COUNT_KEYS)
        if tck is not None:
            cnt, cerr = parse_non_negative_int(tcv, field_name=tck)
            if cerr is not None or cnt is None:
                issues.append(cerr or f"{tck} invalid")
            else:
                found_valid = True
                if cnt > 0:
                    hit_ids.append(ev.id)

        etk, etv = _first_present(d, ERROR_TYPE_KEYS)
        if etk is not None and etv is not None:
            if isinstance(etv, str) and etv.strip():
                found_valid = True
                if "timeout" in etv.lower():
                    hit_ids.append(ev.id)
            else:
                issues.append(f"{etk} invalid ({type(etv).__name__})")

        if found_valid:
            valid_ids.append(ev.id)

    if hit_ids:
        return True, list(dict.fromkeys(hit_ids)), None
    if valid_ids and not issues:
        return False, list(dict.fromkeys(valid_ids)), None
    return None, ids, "; ".join(dict.fromkeys(issues)) or "missing timeout metrics/error_type fields"


def inspect_latency_elevation(evs: list[Evidence]) -> tuple[bool | None, list[str], str | None]:
    """Evaluate elevated latency strictly against baseline (> LATENCY_SPIKE_RATIO)."""
    ids = [e.id for e in evs]
    if not evs:
        return None, [], "latency evidence unavailable"

    issues: list[str] = []
    result: bool | None = None

    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}
        if "high_latency" in d:
            bval, berr = parse_strict_bool(d["high_latency"])
            if berr is not None:
                issues.append(f"high_latency: {berr}")
            else:
                result = bval
                continue

        lk, lv = _first_present(d, LATENCY_KEYS)
        bk, bv = _first_present(d, BASELINE_LATENCY_KEYS)
        if lk is not None and bk is not None:
            lat, lerr = parse_non_negative_number(lv, field_name=lk)
            base, berr = parse_positive_number(bv, field_name=bk)
            if lerr or berr or lat is None or base is None:
                issues.extend(x for x in (lerr, berr) if x)
            else:
                result = lat > base * LATENCY_SPIKE_RATIO
        elif lk is not None or bk is not None:
            issues.append("incomplete latency pair (need both latency and positive baseline)")

    if result is not None:
        return result, ids, None
    return None, ids, "; ".join(dict.fromkeys(issues)) or "missing latency and baseline fields"


def inspect_local_network_or_dns(evs: list[Evidence]) -> tuple[bool | None, list[str], str | None]:
    """Detect local DNS/TCP/TLS/network transport errors WITHOUT `str(d).lower()`.

    False boolean flags (e.g. `{"tls_error": False}`) NEVER trigger a match.
    """
    ids = [e.id for e in evs]
    if not evs:
        return None, [], "network/response evidence unavailable"

    hit_ids: list[str] = []
    explicit_false_ids: list[str] = []
    status_covered_ids: list[str] = []
    issues: list[str] = []

    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}

        # 1. Explicit boolean flags — only literal True is a hit.
        for bkey in NETWORK_BOOL_KEYS:
            if bkey in d:
                bval, berr = parse_strict_bool(d[bkey])
                if berr is not None:
                    issues.append(f"{bkey}: {berr}")
                elif bval is True:
                    hit_ids.append(ev.id)
                elif bval is False:
                    explicit_false_ids.append(ev.id)

        # 2. Explicit error_type string.
        etk, etv = _first_present(d, ERROR_TYPE_KEYS)
        if etk is not None and etv is not None:
            if isinstance(etv, str):
                et_lower = etv.lower()
                if any(m in et_lower for m in NETWORK_ERROR_MARKERS):
                    hit_ids.append(ev.id)
            else:
                issues.append(f"{etk} invalid ({type(etv).__name__})")

        # 3. Explicit error message list (strings only — never dict reprs).
        elk, elv = _first_present(d, ERROR_LIST_KEYS)
        if elk is not None:
            if isinstance(elv, list):
                for item in elv:
                    if isinstance(item, str) and any(m in item.lower() for m in NETWORK_ERROR_MARKERS):
                        hit_ids.append(ev.id)
            else:
                issues.append(f"{elk} invalid ({type(elv).__name__})")

        # 4. Valid HTTP status coverage (proves upstream responded).
        has_cov, pos_codes, st_issues = inspect_single_record_statuses(d)
        issues.extend(st_issues)
        if has_cov and pos_codes:
            status_covered_ids.append(ev.id)

    if hit_ids:
        return True, list(dict.fromkeys(hit_ids)), None
    if (status_covered_ids or explicit_false_ids) and not issues:
        covered = list(dict.fromkeys(status_covered_ids + explicit_false_ids))
        return False, covered, None
    return None, ids, "; ".join(dict.fromkeys(issues)) or "missing transport error or HTTP response fields"


def inspect_peer_status(evs: list[Evidence]) -> tuple[str, list[str], str | None]:
    """Classify usable peer-consumer health observations.

    Supports both `peers[]`/`consumers[]` AND workflow's aggregate `affected_peers`.
    Returns `(state, evidence_ids, reason)` where `state` is one of:
    `'affected_429' | 'affected_auth' | 'affected_error' | 'healthy' | 'unknown'`.
    """
    ids = [e.id for e in evs]
    if not evs:
        return "unknown", [], "peer_consumer_health unavailable"

    any_429 = False
    any_auth = False
    any_error = False
    any_healthy = False
    any_valid_data = False
    issues: list[str] = []

    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}

        # Shape 1: detailed peer/consumer list.
        plk, peers = _first_present(d, PEER_LIST_KEYS)
        if plk is not None:
            if not isinstance(peers, list):
                issues.append(f"{plk} invalid type {type(peers).__name__}")
                continue
            if not peers:
                issues.append(f"{plk} is empty")
                continue
            for idx, peer in enumerate(peers):
                if not isinstance(peer, dict):
                    issues.append(f"{plk}[{idx}] is not a dict")
                    continue
                status_raw = peer.get("status")
                status = status_raw.strip().lower() if isinstance(status_raw, str) else ""

                _, p_codes, p_issues = inspect_single_record_statuses(peer)
                issues.extend(p_issues)

                err_rate: float | None = None
                if "error_rate" in peer:
                    err_rate, er_err = parse_non_negative_number(peer["error_rate"], field_name=f"{plk}[{idx}].error_rate")
                    if er_err:
                        issues.append(er_err)

                to_rate: float | None = None
                if "timeout_rate" in peer:
                    to_rate, tr_err = parse_non_negative_number(peer["timeout_rate"], field_name=f"{plk}[{idx}].timeout_rate")
                    if tr_err:
                        issues.append(tr_err)

                rl_flag: bool | None = None
                if "rate_limited" in peer:
                    rl_flag, rl_err = parse_strict_bool(peer["rate_limited"])
                    if rl_err:
                        issues.append(rl_err)

                auth_flag: bool | None = None
                if "auth_error" in peer:
                    auth_flag, au_err = parse_strict_bool(peer["auth_error"])
                    if au_err:
                        issues.append(au_err)

                hl_flag: bool | None = None
                if "high_latency" in peer:
                    hl_flag, hl_err = parse_strict_bool(peer["high_latency"])
                    if hl_err:
                        issues.append(hl_err)

                peer_errs_str = ""
                if isinstance(peer.get("errors"), list):
                    peer_errs_str = " ".join(str(x) for x in peer["errors"] if isinstance(x, str))
                elif isinstance(peer.get("errors"), str):
                    peer_errs_str = peer["errors"]

                if 429 in p_codes or rl_flag is True or "429" in peer_errs_str or status == "throttled":
                    any_429 = True
                    any_valid_data = True
                elif (p_codes & set(HTTP_AUTH_CODES)) or auth_flag is True:
                    any_auth = True
                    any_valid_data = True
                elif (
                    status in DEGRADED_STATUS_VALUES
                    or (err_rate is not None and err_rate > PEER_ERROR_RATE_THRESHOLD)
                    or (p_codes & set(HTTP_5XX_CODES))
                    or (to_rate is not None and to_rate > PEER_TIMEOUT_RATE_THRESHOLD)
                    or hl_flag is True
                ):
                    any_error = True
                    any_valid_data = True
                elif status in HEALTHY_STATUS_VALUES:
                    any_healthy = True
                    any_valid_data = True
            continue

        # Shape 2: Relay workflow aggregate count `affected_peers` (with optional `total_peers`).
        apk, apv = _first_present(d, AFFECTED_PEERS_KEYS)
        if apk is not None:
            aff_count, aerr = parse_non_negative_int(apv, field_name=apk)
            if aerr is not None or aff_count is None:
                issues.append(aerr or f"{apk} invalid")
                continue

            tpk, tpv = _first_present(d, TOTAL_PEERS_KEYS)
            total_count: int | None = None
            if tpk is not None:
                total_count, terr = parse_non_negative_int(tpv, field_name=tpk)
                if terr is not None or total_count is None:
                    issues.append(terr or f"{tpk} invalid")
                    continue
                if total_count == 0:
                    issues.append(f"{tpk}=0; no peer consumers checked")
                    continue
                if aff_count > total_count:
                    issues.append(f"invalid peer counts: {apk} ({aff_count}) > {tpk} ({total_count})")
                    continue

            any_valid_data = True
            if aff_count > 0:
                any_error = True
            else:
                # Zero affected peers (with either total_peers > 0 or omitted aggregate convention).
                any_healthy = True
            continue

        # Shape 3: top-level status strings / booleans.
        p429_val, p429_err = parse_strict_bool(d["peer_429"]) if "peer_429" in d else (None, None)
        if p429_err:
            issues.append(f"peer_429: {p429_err}")
        pauth_val, pauth_err = parse_strict_bool(d["peer_auth_error"]) if "peer_auth_error" in d else (None, None)
        if pauth_err:
            issues.append(f"peer_auth_error: {pauth_err}")

        st_key, st_val = _first_present(d, ("peer_status", "status"))
        st = st_val.strip().lower() if isinstance(st_val, str) else ""
        if p429_val is True or st == "throttled":
            any_429 = True
            any_valid_data = True
        elif pauth_val is True:
            any_auth = True
            any_valid_data = True
        elif st in DEGRADED_STATUS_VALUES:
            any_error = True
            any_valid_data = True
        elif st in HEALTHY_STATUS_VALUES:
            any_healthy = True
            any_valid_data = True
        elif st_key is not None and not isinstance(st_val, str):
            issues.append(f"{st_key} invalid type {type(st_val).__name__}")

    if any_429:
        return "affected_429", ids, None
    if any_auth:
        return "affected_auth", ids, None
    if any_error:
        return "affected_error", ids, None
    if any_healthy and not issues:
        return "healthy", ids, None
    if any_healthy and issues:
        return "unknown", ids, "; ".join(dict.fromkeys(issues))
    return "unknown", ids, "; ".join(dict.fromkeys(issues)) or "indeterminate peer data"


def inspect_provider_health(evs: list[Evidence]) -> tuple[str, list[str], str | None]:
    """Classify provider health from status strings OR workflow probe counts.

    Probe count rules:
    - `total_probes == 0` -> `'unknown'` (no probes executed)
    - `failed_probes > total_probes` -> `'unknown'` (inconsistent counts)
    - `failed_probes > 0` with `total_probes >= failed_probes` -> `'degraded'`
    - `failed_probes == 0` with `total_probes > 0` -> `'healthy'`

    Returns `('degraded' | 'healthy' | 'unknown' | 'other', evidence_ids, reason)`.
    """
    ids = [e.id for e in evs]
    if not evs:
        return "unknown", [], "provider_health unavailable"

    issues: list[str] = []
    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}

        # Shape 1: status string.
        sk, sv = _first_present(d, PROVIDER_STATUS_KEYS)
        if sk is not None:
            if not isinstance(sv, str) or not sv.strip():
                issues.append(f"{sk} invalid or empty ({sv!r})")
            else:
                st = sv.strip().lower()
                if st in DEGRADED_STATUS_VALUES:
                    return "degraded", [ev.id], None
                if st in HEALTHY_STATUS_VALUES:
                    return "healthy", [ev.id], None
                return "other", [ev.id], f"nondiscriminating provider status '{st}'"

        # Shape 2: Relay workflow probe counts `total_probes` / `failed_probes`.
        tpk, tpv = _first_present(d, TOTAL_PROBES_KEYS)
        fpk, fpv = _first_present(d, FAILED_PROBES_KEYS)
        if tpk is not None and fpk is not None:
            total, terr = parse_non_negative_int(tpv, field_name=tpk)
            failed, ferr = parse_non_negative_int(fpv, field_name=fpk)
            if terr or ferr or total is None or failed is None:
                issues.extend(x for x in (terr, ferr) if x)
                continue
            if total == 0:
                issues.append(f"{tpk}=0; no probes executed")
                continue
            if failed > total:
                issues.append(f"invalid probe counts: {fpk} ({failed}) > {tpk} ({total})")
                continue
            if failed > 0:
                return "degraded", [ev.id], None
            return "healthy", [ev.id], None
        if tpk is not None or fpk is not None:
            issues.append("incomplete probe counts (need both total_probes and failed_probes)")

    return "unknown", ids, "; ".join(dict.fromkeys(issues)) or "incomplete provider status"


def inspect_provider_auth_incident(evs: list[Evidence]) -> tuple[bool | None, list[str], str | None]:
    """Evaluate whether provider health reports an authentication/identity incident."""
    ids = [e.id for e in evs]
    if not evs:
        return None, [], "provider_health unavailable"

    issues: list[str] = []
    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}
        if "provider_auth_incident" in d:
            bval, berr = parse_strict_bool(d["provider_auth_incident"])
            if berr is not None:
                issues.append(f"provider_auth_incident: {berr}")
            else:
                return bval, [ev.id], None

        ic = d.get("incident_component")
        if isinstance(ic, str) and "auth" in ic.lower():
            return True, [ev.id], None

    # Fall back to provider health only for explicit healthy status / healthy probes.
    pstate, pids, preason = inspect_provider_health(evs)
    if pstate == "healthy":
        return False, pids, None
    return None, ids, "; ".join(dict.fromkeys(issues)) or preason or "provider auth subsystem not specified"


def inspect_auth_detail_flags(evs: list[Evidence]) -> bool:
    """Return True if any usable record explicitly sets a local auth detail bool to True."""
    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}
        for key in AUTH_DETAIL_BOOL_KEYS:
            bval, _ = parse_strict_bool(d.get(key))
            if bval is True:
                return True
    return False


def inspect_changes(evs: list[Evidence]) -> tuple[str, list[str], str | None]:
    """Classify recent change history as `'relevant' | 'unrelated' | 'unknown'`."""
    ids = [e.id for e in evs]
    if not evs:
        return "unknown", [], "recent_changes unavailable"

    relevant_found = False
    unrelated_found = False
    issues: list[str] = []

    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}
        clk, clv = _first_present(d, CHANGE_LIST_KEYS)
        if clk is None:
            issues.append("missing changes list")
            continue
        if not isinstance(clv, list):
            issues.append(f"{clk} invalid type {type(clv).__name__}")
            continue
        if not clv:
            issues.append(f"{clk} is empty")
            continue
        for ch in clv:
            if not isinstance(ch, dict):
                issues.append("change entry is not a dict")
                continue
            affects, _ = parse_strict_bool(ch.get("affects_target_path")) if "affects_target_path" in ch else (None, None)
            relevant, _ = parse_strict_bool(ch.get("relevant")) if "relevant" in ch else (None, None)
            scope = ch.get("scope")
            scope_str = scope.strip().lower() if isinstance(scope, str) else ""
            if affects is True or relevant is True:
                relevant_found = True
            elif affects is False or scope_str in UNRELATED_CHANGE_SCOPES:
                unrelated_found = True

    if relevant_found:
        return "relevant", ids, None
    if unrelated_found:
        return "unrelated", ids, None
    return "unknown", ids, "; ".join(dict.fromkeys(issues)) or "no decisive relevant/unrelated change metadata"


def has_deployment_signal(evs: list[Evidence]) -> bool:
    """Return True if usable evidence mentions a non-empty deployment/change list or ID."""
    for ev in evs:
        d = ev.redacted_value if isinstance(ev.redacted_value, dict) else {}
        clk, clv = _first_present(d, CHANGE_LIST_KEYS)
        if clk is not None and isinstance(clv, list) and len(clv) > 0:
            return True
        dk, dv = _first_present(d, DEPLOY_ID_KEYS)
        if dk is not None and isinstance(dv, str) and dv.strip():
            return True
    return False
