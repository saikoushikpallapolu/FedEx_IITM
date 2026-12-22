# Relay — API Failure Investigation Module

Reusable backend-only library for investigating **API Failures, Rate Limits, and Dependency Issues** inside Relay's central Proof Loop (`Live Signal → Triage → Scope → Proof Loop → Diagnosis`).

> **Scope note:** This module is a library called by Relay's central LangGraph workflow. It does **not** run its own agent loop, global Gemini client, global budget manager, database, NetworkX graph builder, or duplicate proof gate.

## Directory Layout

```text
api_failure/
├── __init__.py               # Public module exports
├── contracts_stub.py         # TEMPORARY Protocols & Pydantic stubs (swap with shared Relay models later)
├── schemas.py                # Typed Pydantic models (ApiFailureFindings, Hypothesis, VerificationResult, ...)
├── redaction.py              # Secret/header/URL/PII masking & untrusted-data framing
├── llm.py                    # LLMClient Protocol, GeminiAdapter (httpx, injected), FakeLLM, citation validator
├── playbook.py               # 9 API failure scenarios, tool metadata for (D×Q)/(1+L+C) ranking
├── tools.py                  # 11 read-only typed tool wrappers + TOOL_REGISTRY
├── evidence_collector.py     # UTC normalization, clock uncertainty, deduplication, UNKNOWN enforcement
├── hypotheses.py             # 3–5 competing hypotheses (always incl. 1 open alternative)
├── analyzer.py               # Evidence evaluator, causal edge builder, compound symptom separator
├── verification.py           # Optional isolated replay adapter (performed|unsupported|unsafe|unavailable)
├── examples/
│   ├── sample_incident_input.json
│   └── sample_incident_output.json
└── tests/
    ├── conftest.py
    ├── test_rate_limit.py
    ├── test_server_failure.py
    ├── test_timeout.py
    ├── test_authentication.py
    ├── test_security.py
    ├── test_unknown_evidence.py
    └── test_peer_comparison.py
```

## Supported Failure Scenarios

1. HTTP 429 – Rate limiting (quota reduction vs request-rate increase vs retry amplification)
2. HTTP 500 – Internal server errors
3. HTTP 503 – Service unavailable
4. Request timeouts
5. Abnormally high latency (including without HTTP errors)
6. HTTP 401/403 – Authentication and permission failures (local expiry/perms vs provider auth incident)
7. External dependency failures
8. Excessive retries and retry amplification
9. Connectivity and DNS-related failures (vs upstream provider outage)

## Setup & Offline Testing

No extra dependencies are required beyond the existing Python 3.13 environment (`pydantic`, `httpx`, `pytest`).

Run the complete offline test suite (no `GEMINI_API_KEY` or network access needed):

```powershell
python -m pytest backend/app/failure_modules/api_failure/tests -v
```

## Integration with Relay's Central Engine

### Option A — Collect and analyze in one call

```python
from backend.app.failure_modules.api_failure import (
    IncidentContext,
    analyze_api_failure,
)

findings = analyze_api_failure(
    incident=incident_context,
    connector=shared_readonly_connector,
    llm_client=injected_llm_client,  # optional; None runs deterministically
    budget=shared_budget_context,    # optional; enforces call/deadline limits
    run_verification=False,          # optional isolated replay
)
```

### Option B — Evaluate pre-collected evidence from the central Proof Loop

```python
from backend.app.failure_modules.api_failure import evaluate_collected_evidence

findings = evaluate_collected_evidence(
    incident=incident_context,
    bundle=collected_bundle,
    llm_client=injected_llm_client,
)
```

### Gemini Configuration (Optional, Injected)

This module never creates a global Gemini client or hardcodes keys/model names. When running live, Relay's central engine may construct and inject a `GeminiAdapter` (or its own shared client implementing `LLMClient`):

```dotenv
GEMINI_API_KEY=
GEMINI_MODEL=
```

```python
from backend.app.failure_modules.api_failure import GeminiAdapter

adapter = GeminiAdapter.from_env(temperature=0.0)
```

### Swapping Temporary Stubs for Shared Contracts

`contracts_stub.py` is marked `TEMPORARY`. Once Relay's shared packages exist, replace imports from `contracts_stub.py` with:

- `Evidence`, `PredictionState`, `ConfidenceStatus` → `backend/app/models/`
- `ToolResponse`, `ApiConnectorProtocol`, `DependencyGraphSnapshot` → `backend/app/connectors/`
- `BudgetContext`, `LLMClient` → `backend/app/core/`

### Shared Tool Registry Exports

`tools.py` exposes `TOOL_REGISTRY` and `get_tool_descriptors()` covering:

- Shared names: `get_metrics`, `get_recent_errors`, `get_recent_changes`, `get_dependencies`, `compare_runs`
- API-specific names: `get_api_metrics`, `get_api_responses`, `get_retry_history`, `get_quota_history`, `get_peer_consumer_health`, `get_provider_health`

## Hard Rules Enforced

- **Exact 4 prediction states:** `SUPPORTS`, `CONTRADICTS`, `NEUTRAL`, `UNKNOWN`.
- **Denied/missing/stale/incomplete = `UNKNOWN`:** Never treated as healthy, never weakens a rival, never satisfies a proof gate.
- **No quota-reduction claim without corroboration:** HTTP 429 alone or peer HTTP 429 alone does not emit a `quota_reduced_caused_http_429` causal edge; quota history must corroborate it.
- **No invented citations:** Every evidence ID returned by the LLM is checked against retrieved IDs; invalid IDs are captured in `findings.invalid_citations`.
- **Compound incidents:** Unrelated schema, SQL, or transformation errors remain separated in `findings.unexplained_symptoms`.
- **Read-only security:** Secrets/headers/URL params/PII are redacted before storage or LLM prompts; untrusted logs are wrapped in `<untrusted_data>` delimiters.
- **No duplicate proof gate or confidence scorer:** Central Relay owns source validity, temporal order, mechanism, alternatives, and final confidence (`supported/high`, `supported/moderate`, `suspected/low`, `inconclusive`).

## Example Artifacts

- Input: [`examples/sample_incident_input.json`](examples/sample_incident_input.json)
- Output: [`examples/sample_incident_output.json`](examples/sample_incident_output.json)
