# Relay live investigations

This branch builds on the original API failure module, proof engine and frontend. It connects them through a LangGraph workflow and adds a local shipment visibility simulator, a dashboard and review tools. All shipment data in the demo is synthetic. Tracking lag measures stale updates, not late packages.

## Run the demo

1. Follow the [setup instructions](../README.md#start). For optional Gemini use, set `GOOGLE_API_KEY` on the server or in a private repository-root `.env` file. Keep it out of Git. Refresh the dashboard after saving. Local mode requires no key.
2. Open **Live flow**, select a hub and choose **Reduce scan API quota**. Check the selected mode before clicking **Simulate & investigate**. Gemini is selected by default when configured.
3. Watch **Production flow** for queue growth, the ingestion error, possible upstream sources and downstream risks. Click a component to inspect its readings. Expand the graph to present it.
4. Switch to **LangGraph investigation**. Watch the executed path and select a node for its latest details. **Replay** slows down recorded transitions without calling Gemini again.
5. Compare the Gemini plan and review, if enabled, with Relay's evidence and proof gates. Use **View report** to see the outcome, investigation log, evidence references and review controls. **Restore service** resets the simulator and lets the queue drain. The simulator also resets the fault after 90 seconds.
6. Compare with **Surge in scan requests**, then try withholding quota history. The same HTTP 429 symptom can have different causes or insufficient evidence to decide.

## What's included

| Area | Changes |
| --- | --- |
| Live pipeline | A one-second worker creates synthetic hub scans, queues them in memory-backed SQLite, processes records and measures publication lag. A lag above five simulated minutes triggers a read-only snapshot. One wall second represents two minutes of queue age. |
| Fault controls | Five hubs and seven live options covering quota reduction, traffic surge, authentication, API outage, schema change, scheduler pause and combined quota plus schema failure. All open tabs share one simulator. |
| Production graph | Eleven components with selectable nodes, directed links, observed errors, inspection candidates, confirmed origins and downstream risks. ETA and notifications are modeled dependencies. |
| Snapshot lab | Sixteen static scenarios, including the seven live cases, challenges, control cases, adjustable impact and offline JSON import. Analysis uses the same investigation workflow. |
| Playbooks | Eleven mechanisms across nine domains. Each guide describes the symptom, predicted observations, rival explanations and matching simulation options. |
| Investigation | FastAPI endpoints and a CLI use a common alert, connector and evidence contract. LangGraph observes, classifies, proposes, plans, collects, verifies and reports. Independent reads run concurrently. The graph can stop on a false alarm or reopen verification. |
| Gemini | Two stages with one optional retry each for transient errors (four requests maximum). The planner suggests hypotheses and reads. A separate review receives scoped evidence without the investigator's ranking. The UI shows summaries, suggested checks, review flags, model, time, available token counts and fallback state. |
| Proof and safety | Allowlisted read-only tools, source and timestamp checks, dependency paths, API specialist corroboration, rival checks and explicit inconclusive results. Model text alone cannot confirm a cause. |
| Reports | Saved local history, diagnosis, evidence drill-down, graph replay for new runs, tool and model usage, JSON export and human feedback. Review records a decision without changing any shipment service. |

## How Relay decides

The simulator applies a selected fault. It sends an alert and observations to the investigator. The fault selector is excluded from the investigation input. The live simulator also generates some supporting telemetry from its configured state. This is a controlled demonstration, not independent production monitoring.

The [playbooks](../backend/app/workflow/playbooks.py) define the supported mechanisms and numerical checks in code. For throttling, a lower quota with stable traffic supports a quota cut. Demand exceeding an unchanged quota supports a surge. Relay also checks retries, peers, timestamps, source quality and the causal path. Missing observations remain unknown. Local ranking favors checks that distinguish candidates. Gemini can influence the shortlist and ordering within the registered catalog. Final verification is rule-based, and reviewer objections can block confirmation.

### Reviewer correction

An earlier run treated a rejected traffic-surge explanation as an objection to a quota cut. Reviewers now see hypothesis IDs without a proposed winner and scope unsupported claims using `hypothesis_id|claim`. The proof engine separates a rival-specific claim only when the evidence matrix independently contradicts that named rival. It preserves the claim in `rejected_rival_claims`. Unscoped claims, unknown IDs, candidate objections, missing evidence, contradictory evidence and timing conflicts remain blocking. Earlier reports retain their original results.

## Limits and integration

The simulator runs in one local server process. The live queue resets on restart and saved reports stay in the ignored local database. The graph records real node visits, with the browser polling for updates. Very fast nodes can finish between polls. No action is sent to FedEx. Real service integration requires read-only connectors and normalized telemetry. Unrecognized mechanisms may remain inconclusive. The review build runs bounded local counterfactual checks for eligible cases. See [review guide](REVIEW.md).

See the [integration guide](WORKFLOW.md), [sample bundle](example_bundle.json) and [example report](example_report.json) for contracts and setup.

## Verification on this branch

- The frontend type check and production build passed.
- Six focused offline checks passed, covering scoped and unscoped review claims plus the mocked Gemini HTTP contract. Reproduce with `.venv/bin/python -m pytest -q backend/app/workflow/tests/test_workflow.py -k 'reviewer_claim_scope or challenger or gemini_http_contract'`.
- In one live Memphis quota-cut retest, Gemini planning returned HTTP 503 and the local planner took over. The Gemini evidence review succeeded and scoped a rejected claim to traffic. Relay recorded that claim separately and returned **Supported** for the lower quota. This single run verifies the reported failure case, not overall accuracy.
