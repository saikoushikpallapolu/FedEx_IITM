"""Optional isolated replay verification adapter for API failure mechanisms.

A controlled replay tests whether a candidate mechanism is *possible* using
synthetic or approved redacted artifacts with NO production network access,
credentials, restarts, or writes. It can NEVER prove that a mechanism occurred
in a live incident or replace live evidence.

Relay's central proof gate owns:
1. Source validity
2. Temporal order
3. Causal mechanism
4. Alternatives
"""

from __future__ import annotations

from typing import Any

from .schemas import VerificationRequest, VerificationResult, VerificationStatus

_UNSAFE_KEYWORDS = (
    "restart",
    "redeploy",
    "recreate outage",
    "production write",
    "modify credential",
    "rotate key",
    "change iam",
    "delete",
    "drop table",
)


def _simulate_quota_and_retries(artifacts: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    """Purely local deterministic simulation of token-bucket quota & retry amplification."""
    requests_per_min = float(artifacts.get("requests_per_min", 0) or 0)
    quota_per_min = float(artifacts.get("quota_per_min", 0) or 0)
    max_retries = max(0, int(artifacts.get("max_retries", 0) or 0))
    backoff_enabled = bool(artifacts.get("backoff_enabled", True))

    if requests_per_min <= 0 or quota_per_min <= 0:
        return False, {"reason": "Missing positive requests_per_min or quota_per_min."}

    # Simulate one window where throttled requests trigger retries.
    effective_attempts = requests_per_min
    throttled = 0.0
    if effective_attempts > quota_per_min:
        initial_throttled = effective_attempts - quota_per_min
        retry_multiplier = (max_retries * 0.5) if backoff_enabled else float(max_retries)
        effective_attempts = requests_per_min + (initial_throttled * retry_multiplier)
        throttled = max(0.0, effective_attempts - quota_per_min)

    amplification_ratio = round(effective_attempts / requests_per_min, 2)
    reproduced = throttled > 0
    return reproduced, {
        "requests_per_min": requests_per_min,
        "quota_per_min": quota_per_min,
        "max_retries": max_retries,
        "backoff_enabled": backoff_enabled,
        "simulated_effective_attempts": round(effective_attempts, 2),
        "simulated_throttled_count": round(throttled, 2),
        "simulated_amplification_ratio": amplification_ratio,
    }


def _replay_redacted_responses(artifacts: dict[str, Any]) -> tuple[bool, str]:
    """Inspect recorded redacted HTTP responses locally with zero network I/O."""
    responses = artifacts.get("recorded_responses") or []
    if not isinstance(responses, list) or not responses:
        return False, "No redacted response artifacts supplied."

    counts: dict[str, int] = {}
    for item in responses:
        if not isinstance(item, dict):
            continue
        code = str(item.get("status_code", item.get("error_type", "unknown")))
        counts[code] = counts.get(code, 0) + 1

    has_fault = any(
        k in {"429", "500", "502", "503", "504", "401", "403", "timeout", "dns_error"}
        for k in counts
    )
    summary = f"Replayed {len(responses)} redacted response(s): {counts}"
    return has_fault, summary


def run_isolated_verification(request: VerificationRequest) -> VerificationResult:
    """Run an optional, strictly isolated verification check for one hypothesis."""
    mech_lower = f"{request.mechanism} {request.predicted_observation}".lower()

    # Safety gate: refuse any request resembling mutating or live-disruptive actions.
    if any(kw in mech_lower for kw in _UNSAFE_KEYWORDS):
        return VerificationResult(
            method="policy_check",
            status=VerificationStatus.UNSAFE,
            evidence_ids=[],
            coverage="none",
            limitations=[
                "Requested action implies mutation, credential change, restart, or live outage recreation; denied by read-only policy."
            ],
            reproduced_mechanism=None,
            live_corroboration="unverified",
        )

    artifacts: dict[str, Any] = request.available_artifacts or {}
    live_ids = list(request.live_evidence_ids)
    live_status = "corroborated_by_live_ids" if live_ids else "unverified"

    # Provider outages, auth/IAM changes, and DNS failures must NOT be reproduced live.
    if any(kw in mech_lower for kw in ("credential", "permission", "401", "403")):
        return VerificationResult(
            method="read_only_auth_inspection",
            status=VerificationStatus.UNSUPPORTED,
            evidence_ids=live_ids,
            coverage="none",
            limitations=[
                "Auth/permission replay is disabled to avoid touching credentials or IAM.",
                "Rely on read-only expiry metadata, effective permissions, peer status, and live 401/403 evidence.",
            ],
            reproduced_mechanism=None,
            live_corroboration=live_status,
        )

    if any(kw in mech_lower for kw in ("dns", "network", "outage", "provider lowered", "500", "503")) and not artifacts.get("recorded_responses") and not (artifacts.get("requests_per_min") and artifacts.get("quota_per_min")):
        return VerificationResult(
            method="isolated_outage_replay",
            status=VerificationStatus.UNSUPPORTED,
            evidence_ids=live_ids,
            coverage="none",
            limitations=[
                "External provider outages and local network/DNS failures are never reproduced live.",
                "Use provider status, peer consumer health, and redacted transport errors instead.",
            ],
            reproduced_mechanism=None,
            live_corroboration=live_status,
        )

    # Local quota & retry simulation (preferred when parameters are available).
    if (
        "quota_retry_simulation" in request.permitted_methods
        and artifacts.get("requests_per_min")
        and artifacts.get("quota_per_min")
    ):
        reproduced, sim_details = _simulate_quota_and_retries(artifacts)
        return VerificationResult(
            method="quota_retry_simulation",
            status=VerificationStatus.PERFORMED,
            evidence_ids=live_ids,
            coverage="synthetic_local_only",
            limitations=[
                "Isolated synthetic simulation tests only whether the mechanism is mathematically possible.",
                "Does NOT prove the mechanism occurred in the live incident or replace live quota/429 evidence.",
                f"Simulation details: {sim_details}",
            ],
            reproduced_mechanism=reproduced,
            live_corroboration=live_status,
        )

    # Redacted recorded response replay.
    if "redacted_response_replay" in request.permitted_methods and artifacts.get("recorded_responses"):
        reproduced, summary = _replay_redacted_responses(artifacts)
        return VerificationResult(
            method="redacted_response_replay",
            status=VerificationStatus.PERFORMED,
            evidence_ids=live_ids,
            coverage="redacted_artifact_replay",
            limitations=[
                summary,
                "Replay of recorded artifacts confirms only format/mechanism plausibility, never live causation.",
            ],
            reproduced_mechanism=reproduced,
            live_corroboration=live_status,
        )

    return VerificationResult(
        method="isolated_api_replay",
        status=VerificationStatus.UNAVAILABLE,
        evidence_ids=live_ids,
        coverage="none",
        limitations=[
            "No synthetic simulation parameters or approved redacted response artifacts were supplied.",
            "Proceed with live external observations via Relay's central proof gate.",
        ],
        reproduced_mechanism=None,
        live_corroboration=live_status,
    )
