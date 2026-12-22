# Relay Evidence & Verification Engine

Person 3 is the central evidence, graph, proof-gate, confidence and independent verification module. It is reusable across Relay failure classes and does not collect API evidence or duplicate Person 2's LangGraph orchestration.

## Architecture

```mermaid
flowchart LR
  P2[Person 2 findings] --> Engine
  Evidence[Normalized Evidence] --> Store
  Store --> Validator
  Validator --> Matrix
  Graph[Dependency Graph] --> Gates
  Matrix --> Verifier
  Verifier --> Gates
  Gates --> Confidence
  Confidence --> Report
  Counterfactual --> Report
```

## Responsibilities

- `schemas.py`: Pydantic input/output contracts.
- `evidence_store.py`: in-memory and SQLite evidence repositories with deduplication.
- `evidence_validator.py`: source, provenance, citation, freshness, coverage and temporal validation.
- `dependency_graph.py`: NetworkX confirmed/assumed dependency graph.
- `evidence_matrix.py`: deterministic four-state evidence evaluation.
- `proof_gate.py`: four mandatory proof gates.
- `verifier.py`: injected adversarial LLM verification or deterministic offline fallback.
- `confidence.py`: central, capped confidence classification.
- `counterfactual.py`: safe synthetic verification adapters.
- `challenge.py`: blind evidence-withholding challenge.
- `engine.py`: public orchestration API.

## Installation

```powershell
cd FedEx_IITM-main
python -m pip install -r backend/app/investigation/proof_engine/requirements.txt
```

Python 3.11+ is required.

## Offline tests

```powershell
python -m pytest backend/app/investigation/proof_engine/tests -v
```

The tests use synthetic mock observations only and require no Gemini key or internet access.

## Public Python API

```python
from backend.app.investigation.proof_engine import run_proof_engine

report = run_proof_engine(
    incident,
    evidence,
    hypotheses,
    dependency_graph,
    llm_client=None,
    verification_options={
        "run_counterfactual": True,
        "counterfactual_artifacts": {
            "requests_per_min": 10000,
            "quota_per_min": 2000,
        },
    },
)
print(report.model_dump_json(indent=2))
```

## Person 2 integration

Person 2 should supply:

- An incident dictionary or `IncidentContext`.
- Existing API `Evidence` records or JSON compatible with the existing evidence contract.
- Hypothesis dictionaries or `Hypothesis` objects containing `id`, `title`, `mechanism`, `category`, `component`, and optional corroboration IDs.
- A graph dictionary with `nodes` and `edges`, or a `DependencyGraphManager`.
- An optional object implementing `generate_structured(prompt, schema)`.

The engine imports the existing [Evidence contract](../../../failure_modules/api_failure/contracts_stub.py) instead of defining another API evidence model.

## Person 4 integration

`run_proof_engine()` returns a Pydantic `InvestigationReport`. Convert it with `model_dump(mode="json")` for React/dashboard JSON. The report includes root cause, confidence, evidence IDs, dependency path, proof gates, verification, counterfactual status, rivals, missing evidence and warnings.

## Graph example

```json
{
  "nodes": ["provider-api", "ingestion", "reporting"],
  "edges": [
    {"source": "provider-api", "target": "ingestion", "status": "confirmed"},
    {"source": "ingestion", "target": "reporting", "status": "assumed"}
  ]
}
```

Only confirmed edges establish confirmed dependency paths. Assumed edges remain visible.

## Evidence states

Only `SUPPORTS`, `CONTRADICTS`, `NEUTRAL`, and `UNKNOWN` are emitted. Missing, denied, stale, unsupported and partial evidence is never interpreted as healthy evidence.

## Proof gates

1. **Source validity**: valid IDs, sources, provenance, component scope and coverage.
2. **Temporal consistency**: cause precedes effect within uncertainty.
3. **Causal mechanism**: direct support plus a confirmed dependency path.
4. **Rival explanations**: alternatives and contradictions are accounted for.

Gate failure cannot be overridden by an LLM.

## Independent verifier

The injected verifier receives evidence and hypotheses in a separate context and must not receive the final diagnosis or confidence. It is challenged adversarially. Any fabricated evidence IDs are removed. If Gemini or another LLM is unavailable, deterministic verification is used and a warning is returned.

## Counterfactual safety

Counterfactual verification is local and read-only. It supports quota simulations and synthetic fixtures. Provider outages, DNS failures and authentication mechanisms are not reproduced live. Production writes, restarts, IAM changes and credential changes are refused.

## Confidence

- `supported/high`: all gates pass, direct support and external corroboration exist.
- `supported/moderate`: gates pass with noncritical gaps.
- `suspected/low`: plausible candidate but critical evidence is missing.
- `inconclusive`: rivals or contradictions cannot be separated.

No numerical probability is emitted.

## Demonstration

Mock input and output artifacts are available in `examples/`.

```powershell
python -c "import json; from backend.app.investigation.proof_engine import run_proof_engine; d=json.load(open('backend/app/investigation/proof_engine/examples/sample_input.json')); r=run_proof_engine(d['incident'], d['evidence'], d['hypotheses'], d['dependency_graph'], verification_options=d['verification_options']); print(r.model_dump_json(indent=2))"
```

This demonstration uses synthetic mock observations and must not be interpreted as real FedEx or production infrastructure data.
