# Relay

**Evidence-backed incident investigation for shipment data pipelines**

KassaK Squad · Shaastra 2027 FedEx Hackathon

[Live prototype](https://relay-shaastra.pages.dev/) · [Demo video](https://youtu.be/YMpVi4p6q1c) · [Product demo](Relay-Product-Demo.mp4) · [Technical design](docs/Relay_Technical_Design_Document.pdf) · [Sample investigation](docs/traces/quota.json)

A tracking page can be stale while a shipment is still moving. Relay follows the scan pipeline upstream, tests competing explanations and links each supported finding to the observations behind it. Operators can see what was checked, where the fault originated and what evidence is still missing before they decide how to respond.

## Try the deployed prototype

| Entry point | What to try | Data source |
| --- | --- | --- |
| [Investigation simulator](https://relay-shaastra.pages.dev/?simulator) | Inject a fault, follow the Investigation Map and export an incident report. | Synthetic shipment scans processed by a SQLite worker |
| [Live Supabase sandbox](https://relay-shaastra.pages.dev/?demo) | Stall publishing, watch the freshness alert, then resume and verify recovery. No credentials needed. | Real PostgreSQL timestamps from a synthetic shipment feed |
| [Connect your database](https://relay-shaastra.pages.dev/?connect) | Preview visible tables and relationships, select a timestamp and start a freshness monitor. | Your authorized Supabase test database |
| [Interactive walkthrough](docs/demo/index.html) | Review the captured demo screens and benchmark. Open the HTML locally to run the walkthrough. | Saved demonstration |

### Judge walkthrough

1. **Find the cause.** In the simulator, open **Live flow** and choose **Reduce scan API quota**. Start the investigation. Select **View report**, open the **Investigation Map**, and follow one evidence ID back to its source. The quota reduction, steady request demand and HTTP 429 responses support the diagnosis. Use **Restore service** to drain the simulated backlog.
2. **Test what happens when evidence is missing.** Open **Snapshot lab**, select **Provider quota cut** and enable **Hide quota history**. Relay can observe throttling but marks the cause inconclusive. Try **Two simultaneous faults** to see independent quota and contract failures reported together.
3. **Verify recovery against PostgreSQL.** In the Supabase sandbox, **Stall publishing** and wait for the incident. Open **Investigation map** to inspect the late output. Click **Resume publishing** and watch fresh observations confirm recovery.

The optional Gemini mode assists with planning and review. The public demo allows up to 20 Gemini investigations per UTC day across visitors. Choose **Local** for deterministic runs without model calls. A cold Render Free instance can take about a minute to wake up.

## How an investigation works

```mermaid
flowchart LR
    A["Alert or snapshot"] --> B["Observe and classify"]
    B --> C["Generate competing hypotheses"]
    C --> D["Plan the next read"]
    D --> E["Collect and normalize evidence"]
    E --> F["Verify cause and test rivals"]
    F -->|"Unresolved check and budget remains"| D
    F -->|"Supported or inconclusive"| G["Report, trace and review"]
```

| Stage | What Relay does | What the operator sees |
| --- | --- | --- |
| Observe and classify | Compare metrics, run history, dependencies and errors. Decide whether the signal represents a genuine incident, a false alarm or an uncertain alert. | Incident scope, severity and timeline |
| Hypothesize and collect | Rank read-only checks by their ability to distinguish plausible causes. Capture source, timestamp and scope for each observation. | Executed steps, evidence links, tool failures and missing data |
| Verify | Check source validity, temporal order, the causal mechanism and rival explanations. Keep competing causes or report uncertainty when the evidence warrants it. | Proof gates, dependency paths and the supported diagnosis |
| Report and review | Export the result and usage accounting. Record human review decisions. Sample approval packages provide validation and rollback plans for operator-led changes. | RCA, JSON trace, review history and approval package |

The engine covers nine failure classes across pipeline scheduling, schema contracts, SQL transforms, cloud services, access, infrastructure, API dependencies, data quality and application code. Gemini can suggest checks and challenge a candidate. Deterministic policy controls tool execution and whether the evidence supports a cause. Relay records approvals and has no remediation executor. [Workflow and API reference](docs/WORKFLOW.md)

### Connect a Supabase database

1. Use an existing read-only login or create one scoped to the table and timestamp you want to monitor. Relay accepts eligible read-only role names and checks database privileges.
2. In Supabase, copy **Connect → Session pooler** on port **5432**. Use `YOUR_ROLE.PROJECT_REF` as the username and enter that role’s password in Relay. On the hosted service, a direct connection requires a reachable IPv4 endpoint.
3. Continue as guest, click **Connect & preview**, select an indexed `timestamptz` field, and set the freshness threshold to match the expected publishing interval.
4. Click **Start live investigation**. Relay samples the latest visible timestamp every 30 seconds while the backend is awake. Two consecutive late samples trigger a freshness incident. The monitor checks for advancing output and fresh samples before recording recovery. Use **Disconnect & forget** when done.

The monitor reads the selected timestamp and catalog metadata. The topology represents visible tables and declared foreign keys. Personal monitoring pauses while Render Free sleeps. The scheduled public sandbox runs independently. [Supabase setup and troubleshooting](docs/SUPABASE_MONITORING.md)

## Run locally

Use Python 3.13, Node 24 and npm for native setup. From the repository root, run the command for your platform.

| Platform | Start command |
| --- | --- |
| macOS or Linux | `./run.sh` |
| Windows PowerShell | `./run.ps1` |
| Docker | `docker compose up --build` |

Open the [local dashboard](http://127.0.0.1:8080) or the [local OpenAPI reference](http://127.0.0.1:8080/docs). The first run installs dependencies and builds the frontend. Stop the server with Ctrl+C.

Local mode needs no API key. To enable Gemini in the dashboard, set `GOOGLE_API_KEY` in the server environment or the ignored repository-root `.env` file.

### Replay an incident without the dashboard

Run from the repository root in the Python environment prepared by the launcher. On macOS or Linux, use `.venv/bin/python`. For PowerShell, set `$env:PYTHONPATH = "$PWD/.relay/python"` first.

```bash
python -m backend.app.workflow --bundle docs/example_bundle.json
python -m backend.app.workflow --simulate quota --hide-quota
python -m backend.app.workflow --simulate compound
```

The commands print JSON reports. Use `execution` and `trace` for the investigation sequence, `proofs` and `evidence` for the diagnosis, and `usage` for resource accounting. [Archived traces and expected results](docs/traces/README.md)

## Architecture and repository map

| Area | Responsibility |
| --- | --- |
| [Workflow](backend/app/workflow/) | FastAPI endpoints, LangGraph orchestration, playbooks, read-only connectors, simulators and the connected monitor |
| [Proof engine](backend/app/investigation/proof_engine/) | Evidence validation, causal paths, proof gates and independent verification |
| [API failure specialist](backend/app/failure_modules/api_failure/) | API response normalization, throttling and dependency checks |
| [Dashboard](frontend/src/) | React views for live flow, investigation, playbooks, evidence and run history |
| [Hosting](hosting/README.md) | Cloudflare Pages frontend and gateway, Render Python backend and isolated Supabase projects |
| [Connector reference](docs/CONNECTORS.md) | Contracts for authorized read-only integrations |

## Verification and scope

The archived offline benchmark recorded **72/72 exact matches** on 24 synthetic cases with three variants each. The run used 714 read calls, zero model tokens and produced zero invalid citations. The cases share fixture code, so these results measure controlled regression coverage. Production accuracy and FedEx system integration were outside the evaluation. [Benchmark data and per-case results](docs/benchmark.json)

Relay uses synthetic shipment and sales fixtures for fault injection, plus an authorized read-only path for real Supabase timestamp checks. The deployed prototype was exercised with live simulator investigations, sandbox stall and recovery, and successful Supabase ingestion using a column-level read grant.

## Submission artifacts

| Organizer requirement | Where to find it |
| --- | --- |
| Source code | [Repository](./) and the component map above |
| README and setup | [Run locally](#run-locally) and [judge walkthrough](#judge-walkthrough) |
| Design document | [Four-page technical design PDF](docs/Relay_Technical_Design_Document.pdf) |
| Approval packages | [Human-readable packages and linked JSON](docs/approval-packages/README.md) |
| Reasoning traces | [Machine-readable investigation traces and replay commands](docs/traces/README.md) |
| Usage declaration | [Models, AI development assistance, data and services](docs/USAGE_DECLARATION.md) |
