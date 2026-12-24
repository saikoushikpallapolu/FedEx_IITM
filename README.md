# Relay

**KaasaK Squad · Shaastra 2027 FedEx Hackathon**

Relay investigates stale shipment visibility. It retrieves evidence, checks competing explanations, and shows which signals support the diagnosis. When a required observation is missing, it records what remains unknown.

[Open the deployed prototype](https://relay-shaastra.pages.dev/) · [Product demo](Relay-Product-Demo.mp4) · [Interactive walkthrough](docs/demo/index.html)

## Submission

| Organizer requirement | Deliverable |
| --- | --- |
| Source code | [Investigation workflow](backend/app/workflow/), [proof engine](backend/app/investigation/proof_engine/), [API specialist](backend/app/failure_modules/api_failure/), [dashboard](frontend/src/) and [deployment](hosting/) |
| README and setup | This page |
| Technical design | [Four-page design PDF](docs/Relay_Technical_Design_Document.pdf) |
| Approval packages | [Human-readable packages and JSON](docs/approval-packages/) |
| Reasoning traces | [Exported incident traces and replay commands](docs/traces/) |
| Usage declaration | [Models, development assistance, data and services](docs/USAGE_DECLARATION.md) |

## Judge walkthrough

1. Open the [investigation simulator](https://relay-shaastra.pages.dev/?simulator). Choose **Reduce scan API quota** in **Live flow**, run the investigation, then open the report. Follow the checks on the **Investigation Map** and open an evidence ID. Restore service to see the simulated backlog drain.
2. In **Snapshot lab**, try **Provider quota cut** with and without **Hide quota history**. With quota history denied, Relay can still observe throttling but returns an inconclusive cause. **Two simultaneous faults** demonstrates two independent causes, and **Run sales analytics demo** investigates a separate SQLite fixture.
3. Open the [live Supabase sandbox](https://relay-shaastra.pages.dev/?demo), stall publishing, then resume. Real PostgreSQL timestamp samples show a stale output incident and recovery for your browser session. The shipment records are synthetic.
4. To try [your own Supabase test database](https://relay-shaastra.pages.dev/?connect), continue as a guest and provide a dedicated read-only observer URI. Preview the schema and choose a freshness target. See [observer requirements and local PostgreSQL rehearsal](docs/SUPABASE_MONITORING.md). This mode probes indexed timestamps and catalog metadata.

A cold Render Free instance can take about a minute to wake up. While it sleeps, personal monitoring pauses. The scheduled Supabase shipment sandbox runs independently. Public Gemini mode allows up to 20 investigations per UTC day. Select **Local** if the quota is exhausted.

## Run locally

Use Python 3.13, Node 24 and npm. Run the command for your platform from the repository root.

| Platform | Command |
| --- | --- |
| macOS or Linux | `./run.sh` |
| Windows PowerShell | `./run.ps1` |
| Docker | `docker compose up --build` |

Open [the dashboard](http://127.0.0.1:8080) or [the API reference](http://127.0.0.1:8080/docs). The first run installs dependencies. Press Ctrl+C to stop. Keep the local server on loopback. Local mode needs no Gemini key. For optional Gemini planning and verification, set `GOOGLE_API_KEY` on the server or in the ignored repository-root `.env` file. For ingestion and development options see [workflow and connector reference](docs/WORKFLOW.md).

To replay the sample input through the CLI after setup, run the following in the project's Python environment. Use `.venv/bin/python` on macOS or Linux. The Windows launcher installs dependencies in `.relay/python`, so set `$env:PYTHONPATH = "$PWD/.relay/python"` first when running CLI commands from PowerShell.

```bash
python -m backend.app.workflow --bundle docs/example_bundle.json
```

## Scope and verification

The prototype provides read-only RCA and approval-ready recommendations. Review records an operator decision inside Relay. The [sample approval packages](docs/approval-packages/) propose operator-led validation and rollback. The app has no remediation executor. Simulator fault controls change synthetic fixtures only.

The [offline benchmark](docs/benchmark.json) recorded 72/72 exact matches across 24 synthetic cases with three variants each. Those cases share fixture code. The score and timings measure regression coverage under controlled conditions. Relay uses synthetic fixtures and a separate real Supabase monitor. It has no access to FedEx systems and has no measured production accuracy.
