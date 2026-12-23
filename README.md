# Relay · Shipment operations

Relay investigates slow tracking updates and distinguishes stale visibility data from an actual delivery delay. This is a local hackathon prototype. All sample hubs, limits, business thresholds and operational records are simulated. There is no connection to FedEx systems.

[Branch changes and live demo walkthrough](docs/RELAY_CHANGES.md)

## Local review

On Windows with Python 3.12 or 3.13 and Node 24, open PowerShell in this folder and run `./run.ps1`. Use `./run.ps1 -Refresh` after a frontend lock change. Alternatively use `docker compose up --build`. The dashboard binds to [localhost](http://127.0.0.1:8080). Keep the service local. Stop the process with Ctrl+C.

[Walkthrough and connector setup](docs/REVIEW.md) · [Four-page design](docs/Relay_Level1_Design_Brief.pdf) · [Interactive presentation](docs/demo/index.html) · [Recording](docs/demo/Relay-demo.webm) · [Benchmark output](docs/benchmark.json)

## Start

Use Python 3.13, Node 24 and npm on macOS or Linux. From the repository root run the following command. The first run needs package registry access.

```bash
./run.sh
```

Open [the dashboard](http://127.0.0.1:8080) or [the API reference](http://127.0.0.1:8080/docs). Use Ctrl+C to stop the server. To restart with dependencies and a built frontend already present, run `.venv/bin/python -m uvicorn backend.app.workflow.server:app --host 127.0.0.1 --port 8080`. For UI development, run `npm run dev` inside frontend with that API running. Vite proxies /api to port 8080.

## Live flow

Open Live flow, choose a hub and a failure and click **Simulate & investigate**. One wall second advances the simulated queue age by two minutes. Rates are measured per wall second. The scan worker processes SQLite records and the monitor alerts above five simulated minutes. The graph shows the observed ingestion fault and highlights the origin only after verification. Click Restore service to retry the backlog or allow the simulator to reset after 90 seconds. The downstream alert stage represents potential exposure. No notifications are sent.

Local mode makes no model calls. Gemini mode uses GOOGLE_API_KEY or GEMINI_API_KEY and defaults to gemini-3.5-flash-lite unless GEMINI_MODEL is set. Set GOOGLE_API_KEY in the server environment or the ignored repository-root .env file and refresh the dashboard. Gemini is selected by default when a key is present. Use only on a trusted local machine. Model calls are limited to planning and independent review. The event feed shows decisions and read results, including fallback status. The simulator is shared across tabs. The Snapshot lab remains available for the larger set of static scenarios.

## Snapshot walkthrough

1. Click **Snapshot lab**. Keep **Provider quota cut**, choose a hub and run the investigation. Inspect the quota record, processing errors and tracking lag using the evidence ID buttons.
2. Run the same simulation with **Hide quota history** checked. Expect observed throttling with an inconclusive cause. The selected fault is used by the generator only.
3. Select **Request surge**. Demand rises above a stable quota. Compare the two investigations under **Run history**.
4. Try **Two simultaneous faults** and **Stale monitor alert**. Expand **Investigation log** for the decision trace, tools, timings and usage. **Review** records a decision only within Relay. **Export JSON** saves the report.
5. Choose **Analyze a JSON snapshot offline** to run [the sample input](docs/example_bundle.json) or your own bundle. Compare with [example output](docs/example_report.json). IDs and timing vary.

## Person 2 workflow

[Integration guide](docs/WORKFLOW.md) covers the graph, playbooks, connectors, model settings and limitations. The four-page brief describes the review build. The v2 architecture PDF records the original plan. The old standalone proof server on port 8000 and legacy component fixtures are independent examples. The integrated app runs on port 8080.

## Verification

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m backend.app.workflow --simulate compound
.venv/bin/python -m backend.app.workflow --simulate quota --hide-quota
.venv/bin/python -m backend.app.workflow --bundle docs/example_bundle.json
(cd frontend && npm test && npm run lint && npm run build)
```

## Credits and scope

Uses LangGraph, NetworkX, FastAPI, Pydantic, HTTPX, Uvicorn, React, Vite and Lucide under their respective licenses. See requirements.lock and frontend/package-lock.json for versions. Optional Gemini calls use Google's API. Public inspiration for scan history and delivery visibility comes from [FedEx Basic Integrated Visibility](https://developer.fedex.com/api/en-at/catalog/track.html). No claim is made about FedEx internal technology or endorsement.
