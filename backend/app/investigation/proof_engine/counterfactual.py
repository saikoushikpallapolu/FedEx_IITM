from __future__ import annotations

from typing import Any, Iterable

from backend.app.failure_modules.api_failure.contracts_stub import Evidence

from .schemas import CounterfactualResult, Hypothesis


class CounterfactualAdapter:
    UNSAFE_TERMS = (
        "restart",
        "redeploy",
        "production write",
        "rotate credential",
        "change iam",
        "drop table",
        "delete",
        "recreate outage",
    )

    def verify(
        self,
        hypothesis: Hypothesis,
        evidence: Iterable[Evidence],
        artifacts: dict[str, Any] | None = None,
    ) -> CounterfactualResult:
        evidence_list = list(evidence)
        evidence_ids = [ev.id for ev in evidence_list]
        artifacts = artifacts or {}
        mechanism = f"{hypothesis.title} {hypothesis.mechanism}".lower()

        if any(term in mechanism for term in self.UNSAFE_TERMS):
            return CounterfactualResult(
                status="UNSAFE",
                method="policy_check",
                hypothesis_tested=hypothesis.title,
                evidence_ids=evidence_ids,
                coverage="none",
                limitations=[
                    "The requested mechanism implies mutation or live disruption; denied."
                ],
            )

        if any(
            term in mechanism
            for term in ("provider outage", "connectivity", "dns", "network")
        ):
            return CounterfactualResult(
                status="UNSUPPORTED",
                method="isolated_outage_replay",
                hypothesis_tested=hypothesis.title,
                evidence_ids=evidence_ids,
                coverage="live_observation_only",
                limitations=[
                    "Live outages and DNS/network behavior are never recreated."
                ],
            )

        if any(
            term in mechanism
            for term in ("credential", "permission", "authentication", "401", "403")
        ):
            return CounterfactualResult(
                status="UNSUPPORTED",
                method="read_only_auth_inspection",
                hypothesis_tested=hypothesis.title,
                evidence_ids=evidence_ids,
                coverage="metadata_only",
                limitations=["Credentials and IAM are not modified or replayed."],
            )

        if "quota" in mechanism or "429" in mechanism or "rate limit" in mechanism:
            requests = float(artifacts.get("requests_per_min", 0) or 0)
            quota = float(artifacts.get("quota_per_min", 0) or 0)
            if requests <= 0 or quota <= 0:
                return CounterfactualResult(
                    status="UNAVAILABLE",
                    method="quota_retry_simulation",
                    hypothesis_tested=hypothesis.title,
                    evidence_ids=evidence_ids,
                    coverage="none",
                    limitations=[
                        "Positive requests_per_min and quota_per_min synthetic inputs are required."
                    ],
                )
            reproduced = requests > quota
            return CounterfactualResult(
                status="PERFORMED",
                method="quota_retry_simulation",
                hypothesis_tested=hypothesis.title,
                evidence_ids=evidence_ids,
                result={
                    "reproduced_mechanism": reproduced,
                    "synthetic_requests_per_min": requests,
                    "synthetic_quota_per_min": quota,
                },
                coverage="synthetic_local_only",
                limitations=[
                    "This proves mechanism plausibility only, not that it occurred in the live incident."
                ],
                live_corroboration_status="unverified",
            )

        fixture = artifacts.get("fixture")
        if fixture in ("schema", "quality", "sql") and fixture == hypothesis.id:
            # Fixed synthetic controls only. No live credentials, dynamic SQL or external input.
            import sqlite3
            from contextlib import closing

            with closing(sqlite3.connect(":memory:")) as db:
                if fixture == "sql":
                    control, changed = (
                        db.execute("SELECT 12 / ?", (v,)).fetchone()[0] for v in (3, 0)
                    )
                    reproduced = control == 4 and changed is None
                elif fixture == "schema":
                    control = db.execute(
                        "SELECT weight_kg FROM (SELECT 2 AS weight_kg)"
                    ).fetchone()[0]
                    try:
                        db.execute("SELECT weight_kg FROM (SELECT 2 AS mass)")
                        changed = "available"
                    except sqlite3.OperationalError:
                        changed = "missing column"
                    reproduced = control == 2 and changed == "missing column"
                else:
                    query = "WITH sample(id) AS (VALUES (1),(?)) SELECT count(*)-count(distinct id) FROM sample"
                    control, changed = (
                        db.execute(query, (v,)).fetchone()[0] for v in (2, 1)
                    )
                    reproduced = control == 0 and changed > 0
            return CounterfactualResult(
                status="PERFORMED",
                method=fixture + "_synthetic_pair",
                hypothesis_tested=hypothesis.title,
                evidence_ids=evidence_ids,
                result={
                    "reproduced_mechanism": reproduced,
                    "control": control,
                    "changed": changed,
                },
                coverage="synthetic_isolated_fixture",
                limitations=[
                    "Fixed local example only. Cannot establish incident causation."
                ],
            )

        return CounterfactualResult(
            status="UNSUPPORTED",
            method="safe_adapter_selection",
            hypothesis_tested=hypothesis.title,
            evidence_ids=evidence_ids,
            coverage="none",
            limitations=[
                "No safe initial counterfactual method is available for this category."
            ],
        )
