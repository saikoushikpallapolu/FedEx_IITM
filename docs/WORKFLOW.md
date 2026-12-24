# Integration guide

## Runtime and boundaries

The integrated route accepts a single scoped alert and a reader. Each request creates its own investigation context. LangGraph executes observe → classify → hypothesize → plan ⇄ collect → verify → report. Failure of a proof can trigger another round to check remaining alternatives. A later read cannot override an unresolved reviewer objection. An alert clears early only if two distinct sources show acceptable lag, no affected updates, completed scans and healthy processing counters.

The Snapshot lab supplies in-memory timestamped observations. Live flow runs a local SQLite queue with a one-second worker and freezes observations when lag exceeds the configured threshold. Both use synthetic shipment events. Ingestion of real service logs, cross-alert grouping, and ongoing monitoring require the platform team's source adapters. The UI supports file-based snapshots and generated telemetry. Use sanitized internal identifiers only. Do not upload customer records.

## Person 1 · plug in a read-only connector

The entry point is external to the simulator.

```python
from backend.app.workflow import Alert, ConnectorReader, investigate

async def investigate_event(alert_payload, registered_functions):
    alert = Alert.model_validate(alert_payload)
    reader = ConnectorReader(registered_functions)
    return await investigate(alert, reader)
```

Map registered names to trusted async functions accepting keyword arguments site, run, component and time_window. They return a ToolResponse instance or dictionary in the format of [example_bundle.json](example_bundle.json). That file contains the full set of projected fields for the primary example. A missing connector stays unknown. Denial can be represented by PermissionError or a denied envelope. Source adapters must use read-only credentials, implement cancellation, and avoid side effects including consumer offset commits. No tool name from a model is invoked via reflection.

The registry and field allowlist are in [contracts.py](../backend/app/workflow/contracts.py). get_metrics, compare_runs, get_dependencies and get_recent_errors supply the initial scope. Feed counts rather than raw log lines. Tool names are separate from evidence IDs. Use the same run and provenance.site across a bundle, unique source_ref per independent origin, an explicit coverage interval, UTC event_time and captured_at and confirmed topology edges with direction source → target. Missing edge status defaults to assumed. Adapters must attest source authenticity. The workflow can validate consistency only. The sample uses a three-observation path from an upstream component to a processing error to visible impact within a 30-minute window.

### Input schema flexibility note (Q18 / Q75)

The `api_failure` specialist module ([normalize.py](../backend/app/failure_modules/api_failure/normalize.py)) accepts generic field-name aliases (such as `rps`/`qps` for `request_rate`, `limit`/`quota` for `current_quota`, `http_status` for `status_code`, and `affected_peers`/`total_probes`/`failed_probes`) and rejects `bool`-as-numeric, `NaN`, negative, zero-baseline, and non-numeric inputs as `UNKNOWN`. Outside `api_failure`, the shared workflow layer (`workflow/contracts.py` and `workflow/playbooks.py`) enforces the canonical field names listed in [example_bundle.json](example_bundle.json) and fails closed to an honest `Inconclusive` verdict whenever required fields are missing or renamed rather than guessing or crashing.

## Person 2 · investigation design

[playbooks.py](../backend/app/workflow/playbooks.py) describes nine domains and eleven mechanisms. Pipeline starts, schema changes, SQL arithmetic failures, regional messaging disruption, access expiry, worker capacity, API quota, demand or outage, duplicate scans and release regressions each have a quantitative prediction and a rival. Add a Book, define relevant numeric projections, register any new tools and add positive and contradictory tests. The generic fallback broadens reads and abstains if it cannot verify an unfamiliar mechanism. Arbitrary log formats require normalization.

The planner reserves up to four independent reads per round, never schedules the same tool twice in a run, and ranks by how many alternatives a read distinguishes, with source-quality, cost and latency estimates and a small model preference. Costs are heuristics. A run has at most five rounds, 20 reads, two seconds per read and a 60-second overall target. Gemini planning and review each allow one retry after a timeout, connection failure or HTTP 502/503/504, within the overall deadline. Each attempt has a ten-second HTTP timeout. The report counts actual requests (up to four), including retries. Token counts cover only responses with reported usage. The 5-minute freshness target, severity cutoffs (1,000 affected records or triple the lag target for critical), model caps and scenarios are demo choices. Timings measure workflow execution, excluding HTTP, persistence and rendering.

### Optional Gemini

Offline analysis is available without credentials. The dashboard reads GOOGLE_API_KEY or GEMINI_API_KEY from the server environment or the ignored repository-root .env. GEMINI_MODEL optionally overrides the server default. The CLI requires both a key and GEMINI_MODEL in the environment. Use a model supporting structured generateContent responses. Select **Use Gemini** for a simulation or add --gemini to the CLI. Keep keys off the frontend. The upload button always uses offline mode. No key is bundled.

The first request shortlists competing mechanisms and recommends registered tools using only the catalog, signal and aggregate error counts. A fresh second context can challenge one candidate using scoped observations and alternatives without investigator votes. Further candidates use the deterministic verifier. Temperature is zero, seed unspecified and output capped at 1,536 tokens per invocation. Prompts are in [model.py](../backend/app/workflow/model.py) and [verifier.py](../backend/app/investigation/proof_engine/verifier.py). The report contains per-call model names, hashes, latency, token usage where available, and fallback status. Malformed or unavailable responses fall back to deterministic logic. A model cannot assert a confirmed diagnosis, access credentials or request a write. Production use requires external data processing approval. Automated integration tests use HTTPX MockTransport, with no external requests.

## Person 3 · evidence handoff

The graph reuses the API specialist through evaluate_collected_evidence and resolves required tool names after retrieval. It supplies run_proof_engine with scoped evidence, typed per-hypothesis observations, a directed dependency graph, event order and outstanding checks. Confidence, gates, graph traversal and independent review stay in the shared proof engine. Each mechanism gets its own report. Only supported causes appear in root_causes. The integrated path runs isolated quota, schema, SQL and duplicate checks when eligible. Simulated support is capped at moderate. See [the connector guide](CONNECTORS.md) for the read adapters and [the archived traces](traces/) for timelines and read audits. Legacy keyword-only direct calls without typed observations retain separate behavior. Run regression tests through the integrated entry point.

## Person 4 · routes

| Method | Resource | Purpose |
|---|---|---|
| GET | /api/config | Hub, scenario, tool and playbook registry plus model readiness |
| POST | /api/simulate | Simulation, e.g. {"scenario":"quota","site":"MEM","withhold":true,"volume":1840,"gemini":false} |
| POST | /api/investigate | JSON bundle with alert and observations. Optional gemini=true query parameter |
| GET | /api/runs | Most recent 100 local summaries |
| GET | /api/runs/{id} | Detail including tool calls, raw projected observations, hypotheses, proof reports and trace |
| POST | /api/runs/{id}/review | Record decision acknowledge, reopen or reject. No operational action |

Run history uses .relay/runs.db or RELAY_HISTORY. The service is local and single-user. Use the default loopback binding. There is no multi-user authentication, production secrets management, independent source-side write audit, deployment failover or monitored service-level guarantee. The local review record is feedback on a diagnosis. The [submission approval packages](approval-packages/) are offline artifacts linked to report evidence. Synthetic correctness tests cannot establish field accuracy.
