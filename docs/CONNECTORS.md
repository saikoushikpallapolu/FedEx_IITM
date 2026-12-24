# External observation adapters

Set connector environment variables in the server process before launch. The repository-root .env loader covers Gemini keys. Copying connector keys into that file alone does not configure a native launch. Use only an authorized read-only account for each source. Send one scoped Alert from the [interactive API](http://127.0.0.1:8080/docs) to POST /api/sources. Use current UTC observed_at, a three-letter site, an opaque run and alert_id, and the component identifier used by the sources. Never supply credentials in the alert.

| Setting | Contract |
|---|---|
| RELAY_REST_URL | Required fallback. GET /observations/{tool} with site, run, start and end. Return a single ToolResponse shaped like an observation in [the bundle](example_bundle.json). REST was exercised against a loopback fixture. |
| RELAY_PROM_URL | Instant query for relay_observation series labeled site, run, component and field. Fields include lag_min, affected_updates, baseline and throughput. |
| RELAY_LOKI_URL | Most recent JSON aggregate for job relay-errors with site and run labels. Supply counters from get_recent_errors. Set RELAY_WORKER to the processing component. |
| RELAY_GITHUB_REPO | owner/repository. Reads up to ten commits in the window. Commit presence alone never proves deployment or a regression. |
| RELAY_PG_DSN | PostgreSQL view public.relay_observations with site, run_id, tool, component, event_time (timestamptz), data (jsonb). Grant SELECT only. Handles schema, query and scheduler history. Install requirements-postgres.txt into the active Python environment. |

Use HTTPS except on loopback. Optional bearer keys use RELAY_REST_TOKEN, RELAY_PROM_TOKEN, RELAY_LOKI_TOKEN and RELAY_GITHUB_TOKEN. Remote redirects are disabled. Never point to a write-capable service. External adapters other than REST were checked with mocks. Platform-specific mapping and live validation remain necessary. Scope upstream feeds to the alert window. Input should already be sanitized. Audit entries document attempts at the connector boundary and cannot certify a remote system's entire activity.

For runtime dependencies, send edges, traces with path and observed, or pipelines with inputs, output and verified in get_dependencies. Set last_verified_at on registered edges and at on traces. Unverified or stale relationships cannot prove causation. Supply named numeric counters under counters on get_recent_errors and compare_runs to test a previously unknown signal against an independent control. Unknown labels are hashed. Such findings stay open until the mechanism is verified. The catalog still defines which mechanisms can be promoted.
