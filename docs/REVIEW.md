# Relay local review

Start from the repository root with PowerShell, Python 3.12 or 3.13 and Node 24. Run `./run.ps1` and open [the dashboard](http://127.0.0.1:8080). Use `./run.ps1 -Port 8081` for a second instance. Use Ctrl+C in the server terminal to stop. The first run downloads dependencies. On Linux or macOS run `bash run.sh`. With Docker Engine running use `docker compose up --build`. The browser test used the Windows launcher. Only Compose configuration was checked locally.

## Three-minute walkthrough

1. Open **Live flow**, select **Local**, choose **Reduce scan API quota**, then **Simulate & investigate**. A synthetic worker publishes nine of 24 incoming scans per second. Wait for **View report**. Select the LangGraph view to inspect node visits.
2. Read the verified quota reduction and select a purple evidence ID. Open **Timeline** for event time, delay, overlap, path origins and the read audit. In **Diagnosis** expand **Isolated check**. On Live flow click **Restore service**. This control belongs to the local simulator.
3. In **Snapshot lab** choose **Provider quota cut**, enable **Hide quota history**, keep Gemini off and run. Ask what is still known. The answer should distinguish observed throttling from its unverified cause. Compare runs under **Run history**.
4. Try **Two simultaneous faults** with evidence visible. Confirm two causes. Withhold the quota record and check that the schema diagnosis survives. **Stale monitor alert** should clear with corroboration.
5. Open **Snapshot lab** and click **Run sales analytics demo**. An isolated SQLite batch tries to aggregate a column absent from the orders table. The investigator opens the database in read-only mode. Refresh age is a demo assumption. Failure, schema and row counts come from the fixture.
6. Export JSON from the report. **Review** records a decision in local history only. No platform remediation runs.

Open [the interactive walkthrough](demo/index.html) locally and use arrow keys. [Backup recording](demo/Relay-demo.webm) has no narration. Screenshots and video show simulated data. The local server keeps 100 reports under .relay. It has no user authentication. Keep the listener on loopback.

## Verification

After Windows setup, run from PowerShell.

```powershell
$env:PYTHONPATH="$PWD/.relay/python"
python -m pytest -q
python -m backend.app.workflow.benchmark
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
docker compose config --quiet
```

To re-record, use a fresh local server on port 8080 and an environment with Playwright for Python, Microsoft Edge and Playwright FFmpeg installed. Run `python scripts/record_demo.py`. This changes simulator state and adds local reports.

The [benchmark](benchmark.json) uses 24 synthetic cases with three variations per case, including aliases and trace-derived lineage. Labels remain outside the reader and model. Exact match requires the expected set of mechanisms and final status. This is an offline regression suite, with shared fixture code across variants. It does not estimate unseen accuracy. Invalid citations count unavailable or absent supporting IDs. Leak detection scans for a seeded canary. Time excludes HTTP, rendering and history storage. Read-only enforcement is separately tested with a rejected SQLite write and a loopback REST server that records GETs. Review exported examples for [quota](traces/quota.json), [withholding](traces/withheld.json), [compound](traces/compound.json) and [sales](traces/sales.json).

## Usage declaration

All recorded checks and benchmarks used local deterministic planning and verification with zero external model tokens. Gemini planning and review are opt-in for the review walkthrough. The dashboard can default to Gemini when a key exists. Choose Local before starting. The report captures model name, prompt hashes, status, latency, token counts when supplied, fallback and calls. Seed is unspecified for Gemini. Prompt sources live in backend/app/workflow/model.py and backend/app/investigation/proof_engine/verifier.py. The manifest hashes Python sources, dependency locks, normalized snapshots, graph and configuration. See requirements.lock and frontend/package-lock.json for versions. The optional PostgreSQL driver is pinned separately. Never commit provider keys, usernames or identifiable customer data.

## Connected mode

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
