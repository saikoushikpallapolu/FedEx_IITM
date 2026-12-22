from backend.app.failure_modules.api_failure.contracts_stub import PredictionState
from backend.app.investigation.proof_engine.evidence_matrix import EvidenceMatrixBuilder


def test_matrix_supports_quota_hypothesis(evidence, hypotheses):
    matrix = EvidenceMatrixBuilder().build("I1", [evidence], hypotheses)
    assert matrix.entries["E1"]["H1"].state == PredictionState.SUPPORTS
