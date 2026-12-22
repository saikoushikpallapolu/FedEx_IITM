from __future__ import annotations

from .schemas import ConfidenceResult, ProofGateResult


class ConfidenceEvaluator:
    def evaluate(
        self,
        proof: ProofGateResult,
        direct_support: bool,
        external_corroboration: bool,
        unresolved_rivals: bool,
        material_contradictions: bool,
        missing_critical_evidence: bool,
    ) -> ConfidenceResult:
        if proof.failed_gates:
            return ConfidenceResult(
                status="inconclusive",
                explanation=f"Mandatory proof gates failed: {', '.join(proof.failed_gates)}.",
            )

        if missing_critical_evidence:
            return ConfidenceResult(
                status="suspected/low",
                explanation="A plausible candidate exists, but critical evidence remains missing.",
            )

        if unresolved_rivals or material_contradictions:
            return ConfidenceResult(
                status="inconclusive",
                explanation="Competing explanations or material contradictions cannot be separated.",
            )

        if proof.final_gate_status.value == "PASS" and direct_support and external_corroboration:
            return ConfidenceResult(
                status="supported/high",
                explanation="All mandatory proof gates pass, direct evidence supports the mechanism, and live external corroboration exists.",
            )

        if proof.final_gate_status.value == "PASS" and direct_support:
            return ConfidenceResult(
                status="supported/moderate",
                explanation="Mandatory proof gates pass and the cause is supported; noncritical evidence gaps remain.",
            )

        return ConfidenceResult(
            status="inconclusive",
            explanation="The diagnosis is not established by direct, valid, temporally consistent evidence.",
        )
