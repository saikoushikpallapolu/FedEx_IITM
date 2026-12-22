from __future__ import annotations

from typing import Any, Iterable

from backend.app.failure_modules.api_failure.contracts_stub import Evidence

from .schemas import Hypothesis, VerificationResult


class IndependentVerifier:
    def verify(
        self,
        incident: dict[str, Any],
        evidence: Iterable[Evidence],
        hypotheses: Iterable[Hypothesis],
        graph_snapshot: dict[str, Any],
        llm_client: Any | None = None,
    ) -> VerificationResult:
        evidence_list = list(evidence)
        hypothesis_list = list(hypotheses)
        evidence_ids = {ev.id for ev in evidence_list}
        warnings: list[str] = []

        if llm_client is not None:
            prompt = (
                "You are an independent adversarial verifier. You receive no investigator diagnosis or ranking. "
                "Challenge the candidate mechanism, identify supporting and contradictory evidence, "
                "temporal inconsistencies, missing evidence, unsupported claims and alternatives. "
                "Only cite evidence IDs supplied below. Return JSON."
            )
            payload = {
                "incident": incident,
                "evidence": [ev.model_dump(mode="json") for ev in evidence_list],
                "hypotheses": [h.model_dump(mode="json") for h in hypothesis_list],
                "dependency_graph": graph_snapshot,
            }
            schema = {
                "type": "object",
                "properties": {
                    "supporting_evidence_ids": {"type": "array", "items": {"type": "string"}},
                    "contradicting_evidence_ids": {"type": "array", "items": {"type": "string"}},
                    "missing_evidence": {"type": "array", "items": {"type": "string"}},
                    "unsupported_claims": {"type": "array", "items": {"type": "string"}},
                    "temporal_inconsistencies": {"type": "array", "items": {"type": "string"}},
                    "alternative_hypotheses": {"type": "array", "items": {"type": "string"}},
                    "recommended_checks": {"type": "array", "items": {"type": "string"}},
                },
            }
            try:
                if hasattr(llm_client, "generate_structured"):
                    result = llm_client.generate_structured(prompt + "\n" + str(payload), schema)
                else:
                    raise TypeError("Injected LLM client lacks generate_structured")
                get_ids = lambda key: [
                    item for item in result.get(key, []) if isinstance(item, str) and item in evidence_ids
                ]
                invalid = [
                    item
                    for key in ("supporting_evidence_ids", "contradicting_evidence_ids")
                    for item in result.get(key, [])
                    if isinstance(item, str) and item not in evidence_ids
                ]
                if invalid:
                    warnings.append("Verifier cited unknown evidence IDs; unknown citations were removed.")
                return VerificationResult(
                    performed=True,
                    method="fresh_context_adversarial_review",
                    status="completed",
                    supporting_evidence_ids=get_ids("supporting_evidence_ids"),
                    contradicting_evidence_ids=get_ids("contradicting_evidence_ids"),
                    missing_evidence=list(result.get("missing_evidence", [])),
                    unsupported_claims=list(result.get("unsupported_claims", [])),
                    temporal_inconsistencies=list(result.get("temporal_inconsistencies", [])),
                    alternative_hypotheses=list(result.get("alternative_hypotheses", [])),
                    recommended_checks=list(result.get("recommended_checks", [])),
                    warnings=warnings,
                )
            except Exception as exc:
                warnings.append(f"LLM verifier unavailable; deterministic verification used: {type(exc).__name__}")

        supporting = []
        contradicting = []
        missing = []
        for ev in evidence_list:
            text = f"{ev.redacted_value} {ev.provenance}".lower()
            if ev.availability.lower() != "available" or ev.coverage.lower() in {"none", "unknown"}:
                missing.append(ev.id)
            elif ev.availability.lower() == "available" and ev.coverage.lower() in {"complete", "partial"}:
                if "429" in text or "throttl" in text or "quota" in text:
                    supporting.append(ev.id)
                if "healthy" in text or "normal" in text:
                    contradicting.append(ev.id)

        alternatives = [h.title for h in hypothesis_list if h.is_open_alternative]
        missing_titles = [h.title for h in hypothesis_list if h.requires_corroboration]
        return VerificationResult(
            performed=True,
            method="deterministic_offline_verification",
            status="completed",
            supporting_evidence_ids=list(dict.fromkeys(supporting)),
            contradicting_evidence_ids=list(dict.fromkeys(contradicting)),
            missing_evidence=list(dict.fromkeys(missing + missing_titles)),
            unsupported_claims=[],
            temporal_inconsistencies=[],
            alternative_hypotheses=alternatives,
            recommended_checks=[f"Obtain corroborating evidence for: {title}" for title in missing_titles],
            warnings=warnings,
        )
