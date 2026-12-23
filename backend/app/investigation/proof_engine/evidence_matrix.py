from __future__ import annotations

from typing import Iterable

from backend.app.failure_modules.api_failure.contracts_stub import Evidence, PredictionState

from .schemas import EvidenceMatrix, Hypothesis, PredictionResult


class EvidenceMatrixBuilder:
    def build(
        self,
        incident_id: str,
        evidence: Iterable[Evidence],
        hypotheses: Iterable[Hypothesis],
    ) -> EvidenceMatrix:
        evidence_list = list(evidence)
        hypothesis_list = list(hypotheses)
        entries: dict[str, dict[str, PredictionResult]] = {}

        for ev in evidence_list:
            row: dict[str, PredictionResult] = {}
            data = ev.redacted_value or {}
            text = " ".join(
                str(v).lower()
                for v in [ev.component, ev.redacted_value]
            )
            usable = ev.availability.lower() == "available" and ev.freshness.lower() == "fresh"
            usable = usable and ev.coverage.lower() in {"complete", "partial"}

            for hyp in hypothesis_list:
                haystack = f"{hyp.title} {hyp.mechanism} {hyp.category}".lower()
                keywords = {word for word in haystack.replace("/", " ").replace("-", " ").split() if len(word) >= 4}
                matches = sum(1 for word in keywords if word in text)

                if hyp.observations:
                    state = hyp.observations.get(ev.id, PredictionState.NEUTRAL)
                    if not usable or ev.coverage != "complete":
                        state = PredictionState.UNKNOWN
                    explanation = "Scoped playbook prediction against retrieved values."
                elif not usable:
                    state = PredictionState.UNKNOWN
                    explanation = f"Evidence {ev.id} is not usable: {ev.availability}/{ev.freshness}/{ev.coverage}."
                elif "429" in text or "rate_limit" in text or "quota" in text:
                    state = PredictionState.SUPPORTS if "rate_limit" in haystack or "quota" in haystack or "429" in haystack else PredictionState.UNKNOWN
                    explanation = "Observation is relevant to rate-limit/quota evaluation."
                elif "healthy" in text or "normal" in text:
                    state = PredictionState.CONTRADICTS if any(word in haystack for word in ("database", "source", "provider_outage")) else PredictionState.NEUTRAL
                    explanation = "Healthy observation weakens only the matching failure scope."
                elif "deployment" in text or "git change" in text:
                    state = PredictionState.CONTRADICTS if "deployment" in haystack else PredictionState.NEUTRAL
                    explanation = "Deployment observation is scoped to the deployed component."
                elif matches:
                    state = PredictionState.SUPPORTS
                    explanation = "Deterministic keyword/component matching found a relevant mechanism signal."
                else:
                    state = PredictionState.NEUTRAL
                    explanation = "No direct support or contradiction for this hypothesis."

                row[hyp.id] = PredictionResult(
                    hypothesis_id=hyp.id,
                    evidence_id=ev.id,
                    state=state,
                    explanation=explanation,
                    evidence_ids=[ev.id],
                )
            entries[ev.id] = row

        return EvidenceMatrix(
            incident_id=incident_id,
            entries=entries,
            hypotheses=[hyp.id for hyp in hypothesis_list],
        )
