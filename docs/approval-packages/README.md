# Approval packages

These submission examples pair operator proposals with exported Relay reports. The recommendations were prepared from the archived evidence. Human decisions and execution are separate. Every package has zero remediation actions executed.

An authorized owner can approve, reject, or request more information on a pending proposal. Approval records an intent for a future operator-led action. An inconclusive case stays on hold until the evidence gap is resolved.

## Quota cut

**INC-239FCAAC55** · Supported · Pending human review · [Package JSON](quota.json) · [Evidence and trace](../traces/quota.json)

The fixture reported 14 minutes of lag and 1,840 affected updates.

### Restore the previous scan quota

A lower API quota blocked scan updates. Confidence is `supported/moderate`. The causal path is `scan-feed → scan-ingest → tracking-view`. Supporting evidence in the linked trace includes E05, E06, E07, E08, E09, E04, E01, E02, E03.

In the isolated fixture, restore the scan-feed quota from 2,000 to the previously observed 10,000 for the same measurement window. Confirm the scope and approved capacity with the provider owner first.

- **Scope.** scan-feed quota setting, scan-ingest queue, tracking-view output.
- **Risk.** Higher throughput can overload the scan worker or exceed the approved provider allocation.
- **Validation.** Compare HTTP 429 rate and accepted throughput at the same request rate against the pre-change baseline. Confirm the backlog drains, output timestamps advance and tracking lag returns below the configured alert threshold.
- **Rollback.** Restore the recorded pre-change quota setting if resource saturation or error rates rise. Pause the rollout and review the capacity evidence with the owner.

## Two simultaneous faults

**INC-B39CFCB8EF** · Supported · Pending human review · [Package JSON](compound.json) · [Evidence and trace](../traces/compound.json)

The fixture reported 14 minutes of lag and 1,840 affected updates.

### Restore the previous scan quota

A lower API quota blocked scan updates. Confidence is `supported/moderate`. The causal path is `scan-feed → scan-ingest → tracking-view`. Supporting evidence in the linked trace includes E05, E06, E07, E08, E09, E04, E01, E02, E03.

In the isolated fixture, restore the scan-feed quota from 2,000 to the previously observed 10,000 for the same measurement window. Confirm the scope and approved capacity with the provider owner first.

- **Scope.** scan-feed quota setting, scan-ingest queue, tracking-view output.
- **Risk.** Higher throughput can overload the scan worker or exceed the approved provider allocation.
- **Validation.** Compare HTTP 429 rate and accepted throughput at the same request rate against the pre-change baseline. Confirm the backlog drains, output timestamps advance and tracking lag returns below the configured alert threshold.
- **Rollback.** Restore the recorded pre-change quota setting if resource saturation or error rates rise. Pause the rollout and review the capacity evidence with the owner.

### Restore compatibility with the scan contract

A required field was removed. Confidence is `supported/moderate`. The causal path is `scan-contract → scan-ingest → tracking-view`. Supporting evidence in the linked trace includes E10, E11, E04, E01, E02, E03.

Diff the last successful contract against the failing revision, identify the removed required field, and stage a rollback to the last compatible publisher contract. Confirm the actual field and version before approval.

- **Scope.** scan-contract publisher schema, scan-ingest consumer, tracking-view output.
- **Risk.** Reverting a schema can disrupt consumers that already rely on the new revision. Replayed scans may duplicate events.
- **Validation.** Replay representative synthetic scans against both contract revisions and check that required fields are accepted. Compare accepted counts and tracking freshness, and check for duplicate events before widening the change.
- **Rollback.** Save the exact publisher version and configuration before staging. Revert to that version if compatibility or duplication checks fail.

## Quota history denied

**INC-447BAF6D06** · Inconclusive · More information required · [Package JSON](withheld.json) · [Evidence and trace](../traces/withheld.json)

The fixture reported 14 minutes of lag and 1,840 affected updates.

Missing evidence includes Provider quota history (denied). Throttling remains an observed symptom.

- Request read-only quota and configuration history for scan-feed within the incident window.
- Confirm scope and UTC event time, then rerun against observed demand and HTTP 429 responses.
- Keep quota and schema settings unchanged while the cause remains inconclusive.

## Sales analytics schema failure

**INC-AA855E081C** · Supported · Pending human review · [Package JSON](sales.json) · [Evidence and trace](../traces/sales.json)

The fixture reported 18 minutes of lag and 500 affected updates.

### Reconcile the sales transform with the orders schema

A required field was removed. Confidence is `supported/moderate`. The causal path is `orders → sales-transform → sales-dashboard`. Supporting evidence in the linked trace includes E05, E06, E04, E01, E02, E03.

In a disposable copy of the sales fixture, restore the last compatible orders projection for gross_cents, or map the transform to its verified replacement after checking cents, currency and aggregation semantics.

- **Scope.** orders projection, sales-transform aggregation, sales-dashboard refresh.
- **Risk.** An incorrect replacement can silently change financial totals or mix units.
- **Validation.** Replay the same batch in isolated SQLite and confirm the aggregation completes. Reconcile the output total and row count against known fixture values before publishing the refresh.
- **Rollback.** Discard the fixture copy or restore the previous transform revision and keep the last verified dashboard output.
