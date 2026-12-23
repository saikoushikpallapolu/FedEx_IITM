from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from backend.app.failure_modules.api_failure.contracts_stub import Evidence, PredictionState

from .confidence import ConfidenceEvaluator
from .counterfactual import CounterfactualAdapter
from .dependency_graph import DependencyGraphManager
from .evidence_matrix import EvidenceMatrixBuilder
from .evidence_store import InMemoryEvidenceStore
from .evidence_validator import EvidenceValidator
from .proof_gate import ProofGate
from .schemas import (
    ConfidenceResult,
    CounterfactualResult,
    EvidenceCertificate,
    IncidentContext,
    InvestigationReport,
    Hypothesis,
)
from .verifier import IndependentVerifier


def _normalize_hypotheses(values: Iterable[Hypothesis | dict[str, Any]]) -> list[Hypothesis]:
    return [value if isinstance(value, Hypothesis) else Hypothesis.model_validate(value) for value in values]


def _normalize_evidence(values: Iterable[Evidence | dict[str, Any]]) -> list[Evidence]:
    return [value if isinstance(value, Evidence) else Evidence.model_validate(value) for value in values]


def _normalize_incident(incident: IncidentContext | dict[str, Any]) -> IncidentContext:
    return incident if isinstance(incident, IncidentContext) else IncidentContext.model_validate(incident)


def _normalize_graph(graph: Any) -> DependencyGraphManager:
    if isinstance(graph, DependencyGraphManager):
        return graph
    if isinstance(graph, dict):
        normalized: dict[str, Any] = {"nodes": [], "edges": []}
        nodes = graph.get("nodes", [])
        for node in nodes:
            normalized["nodes"].append(
                {"id": str(node) if not isinstance(node, dict) else str(node.get("id", node.get("name", "")))}
            )
        for edge in graph.get("edges", []):
            if isinstance(edge, dict):
                source = edge.get("source_component", edge.get("source"))
                target = edge.get("target_component", edge.get("target"))
                normalized["edges"].append(
                    {
                        "source_component": source,
                        "target_component": target,
                        "direction": edge.get("direction", "upstream_to_downstream"),
                        "evidence_source": edge.get("evidence_source", edge.get("source_id")),
                        "source_evidence_ids": edge.get("source_evidence_ids", []),
                        "status": str(edge.get("status", "ASSUMED")).upper(),
                    }
                )
        return DependencyGraphManager(normalized)
    return DependencyGraphManager()


def run_proof_engine(
    incident: IncidentContext | dict[str, Any],
    evidence: Iterable[Evidence | dict[str, Any]],
    hypotheses: Iterable[Hypothesis | dict[str, Any]],
    dependency_graph: DependencyGraphManager | dict[str, Any] | None = None,
    llm_client: Any | None = None,
    verification_options: dict[str, Any] | None = None,
) -> InvestigationReport:
    verification_options = verification_options or {}
    incident_context = _normalize_incident(incident)
    evidence_list = _normalize_evidence(evidence)
    hypothesis_list = _normalize_hypotheses(hypotheses)
    graph = _normalize_graph(dependency_graph)

    store = InMemoryEvidenceStore()
    for ev in evidence_list:
        ev.provenance.setdefault("incident_id", incident_context.incident_id)
        store.save(ev)

    validator = EvidenceValidator(clock_uncertainty_ms=int(verification_options.get("clock_uncertainty_ms", 0)))
    cited_ids = [
        evidence_id
        for hyp in hypothesis_list
        for evidence_id in hyp.requires_corroboration
        if evidence_id in {ev.id for ev in evidence_list}
    ]
    validation = validator.validate_sources(cited_ids, evidence_list, incident_context.component)

    matrix = EvidenceMatrixBuilder().build(
        incident_context.incident_id,
        evidence_list,
        hypothesis_list,
    )

    support_counts: dict[str, int] = {}
    contradiction_counts: dict[str, int] = {}
    for hyp in hypothesis_list:
        support_counts[hyp.id] = sum(
            1 for row in matrix.entries.values() if getattr(row.get(hyp.id), "state", None) == PredictionState.SUPPORTS
        )
        contradiction_counts[hyp.id] = sum(
            1
            for row in matrix.entries.values()
            if getattr(row.get(hyp.id), "state", None) == PredictionState.CONTRADICTS
        )

    if hypothesis_list:
        candidate = max(
            hypothesis_list,
            key=lambda hyp: (
                support_counts[hyp.id] - contradiction_counts[hyp.id],
                not hyp.is_open_alternative,
            ),
        )
    else:
        candidate = None

    # Evaluate one named hypothesis per symptom, retaining actual rivals for the gate.
    target = verification_options.get("evaluate_id")
    if target is not None:
        candidate = next(h for h in hypothesis_list if h.id == target and h.observations)
    verification = IndependentVerifier().verify(
        incident_context.model_dump(mode="json"),
        evidence_list,
        hypothesis_list,
        graph.export_json(),
        llm_client=llm_client,
    )

    if candidate:
        proof = ProofGate().evaluate(
            candidate,
            evidence_list,
            matrix.entries,
            graph,
            incident_context.component,
            hypothesis_list,
        )
    else:
        proof = ProofGate().evaluate(
            Hypothesis(id="none", title="No candidate", mechanism="unknown", component=incident_context.component),
            evidence_list,
            matrix.entries,
            graph,
            incident_context.component,
            hypothesis_list,
        )

    # A blind reviewer sees every hypothesis. A claim scoped to a rejected
    # rival is informational only when the local matrix independently refutes it.
    # Unscoped, unknown, ambiguous and candidate objections remain blocking.
    if target and candidate and verification.method == "fresh_context_adversarial_review":
        rejected = {
            h.id for h in hypothesis_list
            if h.id != candidate.id and not h.is_open_alternative
            and contradiction_counts.get(h.id, 0) > 0
        }
        blocking = []
        for claim in verification.unsupported_claims:
            scope, separator, detail = claim.partition("|")
            if separator and scope.strip() in rejected and detail.strip() and "|" not in detail:
                verification.rejected_rival_claims.append(claim)
            else:
                blocking.append(claim)
        verification.unsupported_claims = blocking

    if (
        candidate
        and candidate.observations
        and (
            verification.unsupported_claims
            or verification.temporal_inconsistencies
            or verification.contradicting_evidence_ids
            or verification.missing_evidence
        )
    ):
        if proof.final_gate_status.value != "FAIL":
            proof.final_gate_status = type(proof.final_gate_status).INCONCLUSIVE
        if proof.rival_explanations.value != "FAIL":
            proof.rival_explanations = type(proof.final_gate_status).INCONCLUSIVE
        proof.passed_gates = [x for x in proof.passed_gates if x != "RIVAL_EXPLANATIONS"]
        proof.unresolved_questions.append("A reviewer objection requires investigation.")
    missing = sorted(
        ev.id
        for ev in evidence_list
        if ev.availability.lower() != "available"
        or ev.freshness.lower() != "fresh"
        or ev.coverage.lower() in {"none", "unknown"}
    )
    missing.extend(
        req
        for hyp in hypothesis_list
        for req in hyp.requires_corroboration
        if req not in {ev.id for ev in evidence_list}
    )
    if candidate and candidate.observations:
        missing.extend(candidate.unresolved_checks)
    missing = list(dict.fromkeys(missing))

    counterfactual: CounterfactualResult | None = None
    if candidate and verification_options.get("run_counterfactual", True):
        counterfactual = CounterfactualAdapter().verify(
            candidate,
            evidence_list,
            verification_options.get("counterfactual_artifacts"),
        )

    direct_support = bool(candidate and proof.supporting_evidence_ids)
    external_corroboration = bool(
        candidate
        and support_counts[candidate.id] > 0
        and any(
            ev.provenance.get("external_corroboration")
            or ev.provenance.get("peer")
            or ev.provenance.get("source_type") == "external"
            for ev in evidence_list
        )
    )
    unresolved_rivals = bool(
        candidate and any(hyp.id != candidate.id and support_counts[hyp.id] > 0 for hyp in hypothesis_list)
    )
    if candidate and candidate.observations:
        unresolved_rivals = proof.rival_explanations.value != "PASS"
        external_corroboration = False
    material_contradictions = bool(candidate and contradiction_counts[candidate.id] > 0)
    confidence = ConfidenceEvaluator().evaluate(
        proof,
        direct_support=direct_support,
        external_corroboration=external_corroboration,
        unresolved_rivals=unresolved_rivals,
        material_contradictions=material_contradictions,
        missing_critical_evidence=bool(missing),
    )

    root_cause = candidate.title if candidate and confidence.status.startswith("supported/") else None
    status = (
        confidence.status
        if confidence.status in {"supported/high", "supported/moderate", "suspected/low", "inconclusive"}
        else "inconclusive"
    )
    if status.startswith("supported"):
        report_status = "supported"
    elif status.startswith("suspected"):
        report_status = "suspected"
    else:
        report_status = "inconclusive"

    evidence_output = []
    for ev_id in proof.supporting_evidence_ids + proof.contradicting_evidence_ids:
        ev = store.get(ev_id)
        if ev:
            evidence_output.append(
                {
                    "id": ev.id,
                    "role": "root_cause" if ev_id in proof.supporting_evidence_ids else "contradiction",
                    "state": "SUPPORTS" if ev_id in proof.supporting_evidence_ids else "CONTRADICTS",
                }
            )

    dependency_path: list[str] = []
    if candidate:
        paths = graph.confirmed_paths(candidate.component, incident_context.component)
        if paths:
            dependency_path = paths[0]

    rival_causes = [
        hyp.title for hyp in hypothesis_list if candidate and hyp.id != candidate.id and support_counts[hyp.id] > 0
    ]
    warnings = list(validation.warnings)
    warnings.extend(validation.invalid_citations)
    warnings.extend(verification.warnings)

    certificate = EvidenceCertificate(
        certificate_id=f"CERT-{incident_context.incident_id}",
        incident_id=incident_context.incident_id,
        evidence_ids=[ev.id for ev in evidence_list],
        claims=[
            {
                "claim": root_cause or "No confirmed root cause",
                "evidence_ids": proof.supporting_evidence_ids,
            }
        ],
        issued_at=datetime.now(timezone.utc),
    )

    return InvestigationReport(
        incident_id=incident_context.incident_id,
        failure_domain=incident_context.failure_domain,
        status=report_status,
        root_cause=root_cause,
        confidence=confidence,
        evidence=evidence_output,
        causal_chain=[candidate.title, incident_context.description or "Incident symptom"] if candidate else [],
        dependency_path=dependency_path,
        proof_gates=proof,
        verification=verification,
        counterfactual=counterfactual,
        rival_causes=rival_causes,
        missing_evidence=missing,
        invalid_citations=validation.invalid_citations,
        warnings=list(dict.fromkeys(warnings)),
        evidence_certificate=certificate,
    )
