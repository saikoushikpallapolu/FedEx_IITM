"""Relay Evidence & Verification Engine."""

from .engine import run_proof_engine
from .schemas import EvidenceStore
from .evidence_store import InMemoryEvidenceStore, SQLiteEvidenceStore
from .evidence_validator import EvidenceValidator
from .dependency_graph import DependencyGraphManager
from .evidence_matrix import EvidenceMatrixBuilder
from .proof_gate import ProofGate
from .verifier import IndependentVerifier
from .confidence import ConfidenceEvaluator
from .counterfactual import CounterfactualAdapter

__all__ = [
    "run_proof_engine",
    "EvidenceStore",
    "InMemoryEvidenceStore",
    "SQLiteEvidenceStore",
    "EvidenceValidator",
    "DependencyGraphManager",
    "EvidenceMatrixBuilder",
    "ProofGate",
    "IndependentVerifier",
    "ConfidenceEvaluator",
    "CounterfactualAdapter",
]
