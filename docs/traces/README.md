# Investigation traces

These archived, machine-readable exports show observable decisions and evidence from Relay's local workflow. They include each executed node, tool selection, result, rule or proof status, and missing evidence. Evidence IDs are scoped to the incident.

| Export | What to verify | Local replay |
| --- | --- | --- |
| [Quota cut](quota.json) | E05 records a lower quota. E06 and E07 distinguish steady demand from throttled responses. The cause is supported. | `python -m backend.app.workflow --bundle docs/example_bundle.json` |
| [Quota history denied](withheld.json) | The investigator still sees throttling. E05 is denied, so Relay holds the root-cause decision. | `python -m backend.app.workflow --simulate quota --hide-quota` |
| [Compound fault](compound.json) | E05 supports the quota change and E10 supports the independent contract change. Both paths are retained. | `python -m backend.app.workflow --simulate compound` |
| [Sales SQLite fixture](sales.json) | Reads expose the failed sales transform and schema mismatch on a separate data path. | In **Snapshot lab**, click **Run sales analytics demo**, then **Export JSON**. |

Run the commands from the repository root in the Python environment from [setup](../../README.md#run-locally). Regenerated IDs and timing can differ. Leave Gemini off to replay in deterministic mode.

Start with `status`, `root_causes`, `missing`, and `stop_reason`. Follow `execution`, `trace` and `plan` for visit order and decision summaries. Cross-reference `proofs` and `evidence` by ID, then inspect `audit` for read outcomes, `timeline` for ordering, and `usage` and `manifest` for provenance and cost. The [approval packages](../approval-packages/) reference these archived IDs directly.
