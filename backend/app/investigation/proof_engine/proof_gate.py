from __future__ import annotations

from typing import Iterable

from backend.app.failure_modules.api_failure.contracts_stub import Evidence, PredictionState

from .evidence_validator import EvidenceValidator
from .schemas import GateStatus, Hypothesis, ProofGateResult
from .dependency_graph import DependencyGraphManager


class ProofGate:
    def evaluate(
        self,
        hypothesis: Hypothesis,
        evidence: Iterable[Evidence],
        matrix_entries: dict[str, dict[str, object]],
        graph: DependencyGraphManager,
        incident_component: str,
        rival_hypotheses: list[Hypothesis],
    ) -> ProofGateResult:
        evidence_list = list(evidence)
        evidence_ids = [ev.id for ev in evidence_list]
        validator = EvidenceValidator()
        source_report = validator.validate_sources(evidence_ids, evidence_list, incident_component)
        invalid_citations = source_report.invalid_citations

        source_status = (
            GateStatus.PASS if source_report.valid and evidence_ids and not invalid_citations else GateStatus.FAIL
        )
        temporal_status = GateStatus.PASS
        temporal_warnings: list[str] = []
        cause_matches = sorted(
            [ev for ev in evidence_list if ev.event_time],
            key=lambda ev: ev.event_time,
        )
        if hypothesis.observations:
            records = {e.id: e for e in evidence_list}
            ids = hypothesis.ordered_ids
            if hypothesis.unresolved_checks or not set(hypothesis.requires_corroboration) <= set(records):
                source_status = GateStatus.INCONCLUSIVE
            if len(ids) < 2 or not set(ids) <= set(records):
                temporal_status = GateStatus.INCONCLUSIVE
            else:
                for left, right in zip(ids, ids[1:]):
                    ok, reason = validator.validate_temporal_order(records[left], records[right])
                    if not ok:
                        temporal_status = GateStatus.FAIL if reason == "violated" else GateStatus.INCONCLUSIVE
                        temporal_warnings.append(f"{left} → {right} {reason}")
                        break
        elif len(cause_matches) >= 2:
            ordered, reason = validator.validate_temporal_order(cause_matches[0], cause_matches[-1])
            if not ordered:
                temporal_status = GateStatus.INCONCLUSIVE if reason == "unordered_overlap" else GateStatus.FAIL
                temporal_warnings.append(reason)
        else:
            temporal_status = GateStatus.INCONCLUSIVE

        supporting: list[str] = []
        contradicting: list[str] = []
        for ev_id, row in matrix_entries.items():
            result = row.get(hypothesis.id)
            state = getattr(result, "state", None)
            if state == PredictionState.SUPPORTS:
                supporting.append(ev_id)
            elif state == PredictionState.CONTRADICTS:
                contradicting.append(ev_id)

        confirmed_paths = []
        if hypothesis.component and incident_component:
            confirmed_paths = graph.confirmed_paths(hypothesis.component, incident_component)
        mechanism_status = GateStatus.PASS if supporting and confirmed_paths else GateStatus.INCONCLUSIVE

        if hypothesis.observations:
            required = set(hypothesis.requires_corroboration)
            if not required or not required.issubset(supporting) or hypothesis.unresolved_checks:
                mechanism_status = GateStatus.INCONCLUSIVE
            if not any(
                all(
                    graph.graph[u][v].get("source_evidence_ids")
                    and set(graph.graph[u][v]["source_evidence_ids"]) <= set(records)
                    for u, v in zip(path, path[1:])
                )
                for path in confirmed_paths
            ):
                mechanism_status = GateStatus.INCONCLUSIVE
        unresolved_supporting = []
        for rival in rival_hypotheses:
            if rival.id == hypothesis.id:
                continue
            rival_support = sum(
                1
                for ev_id, row in matrix_entries.items()
                if getattr(row.get(rival.id), "state", None) == PredictionState.SUPPORTS
            )
            if hypothesis.observations and rival.observations:
                if PredictionState.CONTRADICTS not in rival.observations.values():
                    unresolved_supporting.append(rival.title)
            elif rival_support:
                unresolved_supporting.append(rival.title)

        rival_status = GateStatus.PASS
        if unresolved_supporting or (contradicting and len(contradicting) >= 1):
            rival_status = GateStatus.INCONCLUSIVE
        if contradicting:
            rival_status = GateStatus.FAIL

        statuses = [source_status, temporal_status, mechanism_status, rival_status]
        names = ["SOURCE_VALIDITY", "TEMPORAL_CONSISTENCY", "CAUSAL_MECHANISM", "RIVAL_EXPLANATIONS"]
        passed = [name for name, status in zip(names, statuses) if status == GateStatus.PASS]
        failed = [name for name, status in zip(names, statuses) if status == GateStatus.FAIL]
        unresolved_questions = [h for h in unresolved_supporting]
        unresolved_questions.extend(temporal_warnings)
        unresolved_questions.extend(hypothesis.unresolved_checks)

        if all(status == GateStatus.PASS for status in statuses):
            final = GateStatus.PASS
        elif GateStatus.FAIL in statuses:
            final = GateStatus.FAIL
        else:
            final = GateStatus.INCONCLUSIVE

        return ProofGateResult(
            source_validity=source_status,
            temporal_consistency=temporal_status,
            causal_mechanism=mechanism_status,
            rival_explanations=rival_status,
            passed_gates=passed,
            failed_gates=failed,
            unresolved_questions=list(dict.fromkeys(unresolved_questions)),
            supporting_evidence_ids=list(dict.fromkeys(supporting)),
            contradicting_evidence_ids=list(dict.fromkeys(contradicting)),
            final_gate_status=final,
        )
