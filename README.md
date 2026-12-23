# Relay · Shipment operations

Relay investigates slow tracking updates and distinguishes stale visibility data from an actual delivery delay. This is a local hackathon prototype. All sample hubs, limits, business thresholds and operational records are simulated. There is no connection to FedEx systems.

## Start

Use Python 3.13, Node 24 and npm on macOS or Linux. From the repository root run the following command. The first run needs package registry access.

```bash
./run.sh
```

Open [the dashboard](http://127.0.0.1:8080) or [the API reference](http://127.0.0.1:8080/docs). Use Ctrl+C to stop the server. To restart with dependencies and a built frontend already present, run `.venv/bin/python -m uvicorn backend.app.workflow.server:app --host 127.0.0.1 --port 8080`. For UI development, run `npm run dev` inside frontend with that API running. Vite proxies /api to port 8080.

## Three-minute walkthrough

1. Click **Simulate incident**. Keep **Provider quota cut**, choose a hub and run the investigation. Inspect the quota record, processing errors and tracking lag using the evidence ID buttons.
2. Run the same simulation with **Hide quota history** checked. Expect observed throttling with an inconclusive cause. The selected fault is used by the generator only.
3. Select **Request surge**. Demand rises above a stable quota. Compare the two investigations under **Run history**.
4. Try **Two simultaneous faults** and **Stale monitor alert**. Expand **Investigation log** for the decision trace, tools, timings and usage. **Review** records a decision only within Relay. **Export JSON** saves the report.
5. Choose **Analyze a JSON snapshot offline** to run [the sample input](docs/example_bundle.json) or your own bundle. Compare with [example output](docs/example_report.json). IDs and timing vary.

## Person 2 workflow

[Integration guide](docs/WORKFLOW.md) covers the graph, playbooks, connectors, model settings and limitations. The original design PDFs describe the target architecture. The old standalone proof server on port 8000 and legacy component fixtures are independent examples. The integrated app runs on port 8080.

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
