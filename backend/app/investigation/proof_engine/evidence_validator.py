from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable

from pydantic import BaseModel, ConfigDict

from backend.app.failure_modules.api_failure.contracts_stub import Evidence, ensure_utc
from backend.app.failure_modules.api_failure.evidence_collector import (
    compare_event_order,
    is_evidence_usable,
)


class ValidationReport(BaseModel):
    model_config = ConfigDict(extra="allow")

    valid: bool
    invalid_citations: list[str] = []
    missing_sources: list[str] = []
    missing_provenance: list[str] = []
    unusable_evidence: list[str] = []
    temporal_warnings: list[str] = []
    warnings: list[str] = []


class EvidenceValidator:
    def __init__(self, clock_uncertainty_ms: int = 0) -> None:
        self.clock_uncertainty_ms = clock_uncertainty_ms

    def validate_sources(
        self,
        cited_ids: Iterable[str],
        evidence: list[Evidence],
        component: str | None = None,
    ) -> ValidationReport:
        by_id = {ev.id: ev for ev in evidence}
        invalid = [eid for eid in cited_ids if eid not in by_id]
        missing_sources: list[str] = []
        missing_provenance: list[str] = []
        unusable: list[str] = []

        for ev in evidence:
            if not ev.source_ref:
                missing_sources.append(ev.id)
            if not ev.provenance:
                missing_provenance.append(ev.id)
            if component and ev.component != component:
                unusable.append(ev.id)
            if not is_evidence_usable(ev, allow_partial=True):
                unusable.append(ev.id)

        valid = not invalid and not missing_sources and not missing_provenance
        return ValidationReport(
            valid=valid,
            invalid_citations=invalid,
            missing_sources=missing_sources,
            missing_provenance=missing_provenance,
            unusable_evidence=list(dict.fromkeys(unusable)),
        )

    def validate_temporal_order(
        self,
        cause_evidence: Evidence,
        effect_evidence: Evidence,
    ) -> tuple[bool, str]:
        cause_uncertainty = max(
            float(cause_evidence.provenance.get("clock_uncertainty_ms", 0) or 0),
            float(self.clock_uncertainty_ms),
        )
        effect_uncertainty = max(
            float(effect_evidence.provenance.get("clock_uncertainty_ms", 0) or 0),
            float(self.clock_uncertainty_ms),
        )
        cause = ensure_utc(cause_evidence.event_time)
        effect = ensure_utc(effect_evidence.event_time)
        cause_max = cause + timedelta(milliseconds=cause_uncertainty)
        effect_min = effect - timedelta(milliseconds=effect_uncertainty)
        if cause_max < effect_min:
            status = compare_event_order(cause_evidence, effect_evidence)
            return True, status
        if effect < cause:
            return False, "violated"
        return False, "unordered_overlap"
