# Relay database monitoring

This branch adds a separate connected application. The default build still opens the local nine-class simulator. Keep the simulator API on loopback. The connected app never exposes its simulation or report routes.

## Run a judge demo

For the local rehearsal open [Live flow](http://127.0.0.1:5175/?demo). Select **Stall publishing** in Fault controls, wait for the incident banner, and open **Investigation map**. Select **Resume publishing** and check **Run history** after recovery. The chart shows timestamp ages in seconds. Select a node for details, or expand the graph and press Escape to collapse it.

These controls only appear on the isolated loopback runner using the exact origin above. The hosted demo remains read-only. The local runner samples both scan and publication timestamps. When only publication timestamps are available, the chart omits the scan series. Restarting the local runner clears in-memory history.

Open **Try live demo**. Select either table to inspect real, visible columns and their declared foreign key. The feed is synthetic. The timestamp reads are real. Only the output timestamp is probed for freshness.

In the **isolated demo database only**, run the first statement, wait for two late readings, then run the second statement. No Relay button is needed. Leave the browser closed during part of the test to demonstrate independent monitoring.

```sql
UPDATE relay_lab.control SET stalled = true WHERE id;
-- Wait 25–40 seconds, check the incident and export the report.
UPDATE relay_lab.control SET stalled = false WHERE id;
```

The writer keeps receiving scans throughout. After publication resumes, Relay requires an advancing output timestamp and two fresh readings. A single observation source cannot explain why a writer stalled. The report records the evidence gap and a suggested operator check. The shared audience has read-only access. Approval and rejection are available to personal monitor owners and never execute a repair.

## Local PostgreSQL rehearsal

For the configured Windows rehearsal, open PowerShell in the repository root. The Python controller reads the disposable cluster password from the ignored local setup file. Run each command separately.

```powershell
python .\scripts\demo_feed.py status
python .\scripts\demo_feed.py stall
# Wait for Stale output in the browser before continuing.
python .\scripts\demo_feed.py resume
```

Use an empty disposable PostgreSQL 17 cluster on 127.0.0.1 port 55439 with database postgres. Install requirements.lock and requirements-postgres.txt. Apply scripts/relay_demo.sql only in this sandbox. Set a temporary password on relay_observer. The local rehearsal script currently uses the ephemeral cluster password for both logins, so never use it with real data or reuse the password. Set PGPASSWORD privately in this process only. Run `python -m scripts.local_shipment_demo`. This loopback-only harness holds history in memory and serves only the public sample route on 8095. In a separate shell set VITE_RELAY_API to http://127.0.0.1:8095 and run `npm run dev -- --host 127.0.0.1 --port 5175` from frontend. The ?simulator link needs the existing local API on port 8080.

For the integration test use another **empty** disposable cluster on the same port with the rehearsal stopped. Set RELAY_TEST_LOCAL_PG=1 and PGPASSWORD in that test process. Run `python -m pytest backend/app/workflow/tests/test_connected.py`. It creates schemas, changes the test role and intentionally grants write access to test rejection.

## Hosted configuration, pending live verification

1. Use separate Relay Core and Relay Demo projects. Confirm free capacity before creating either. Use a dedicated private schema owner for scripts/relay_state.sql in Core. Keep relay_private out of exposed API schemas. Only its dedicated owner should access it. Use separate server-side secrets for the state DSN with verified TLS and the Fernet key. Never expose these to Vite.
2. Apply scripts/relay_demo.sql once to the isolated demo project. Set the login password privately. Schedule `SELECT relay_lab.heartbeat()` every five seconds in the demo database, for example with an enabled pg_cron installation using `SELECT cron.schedule('relay-heartbeat','5 seconds','SELECT relay_lab.heartbeat()')`. Only a demo operator should have write access. The demo observer must have access solely to approved synthetic objects. Never point the public demo at customer data.
3. In Core configure Supabase Auth email OTP with the numeric {{ .Token }} in the sign-in email template. Configure the exact production URL. Session tokens stay in browser memory. Reload to leave the session. Sign in again on expiry.
4. Configure RELAY_STATE_DSN, RELAY_MONITOR_KEY (Fernet.generate_key()), RELAY_AUTH_URL, RELAY_PUBLISHABLE_KEY, RELAY_WEB_ORIGIN and RELAY_API_HOST on the private backend. The host is a hostname without a scheme. The web origin includes https:// and no trailing slash. Set RELAY_CA_FILE if a provider root bundle is needed. Never weaken TLS verification. Run `python -m uvicorn backend.app.workflow.connected:app --host 0.0.0.0 --port 8080 --no-access-log` behind HTTPS in an isolated service. Do not publish the Dockerfile's default local server.
5. Run `python -m backend.app.workflow.connected` separately with the state credentials and key, verified CA and the demo observer RELAY_DEMO_URI and RELAY_DEMO_PASSWORD. Bootstrap is insert-only. If rotating demo credentials, replace only the demo record in a planned maintenance window. The worker uses PostgreSQL row locks to serialize samples. Monitor worker liveness and cleanup. Credentials and history are deleted from the live store on disconnect or trial cleanup. Backups follow the operator's retention policy. Keep up to 20 samples and 25 reports per connection.
6. For Cloudflare Pages set root frontend, build npm run build, output dist. Set VITE_RELAY_API to the HTTPS connected API origin, VITE_SUPABASE_URL to the Core API URL, and VITE_SUPABASE_PUBLISHABLE_KEY to the Core publishable key. No other secrets belong in the web build. A separate runtime is needed for Python and the continuous worker.
7. Before public traffic, enforce restricted egress, request limits, per-user and IP rate limits, bounded concurrency and log redaction at the gateway. Verify real Supabase OTP, pooler and direct TLS, network allowlists, RLS, restart, expiry, deletion and two-user isolation. Validate free hosting availability. The current build is for private testing until these checks pass.

## Personal connection

Use the Session pooler URI on port 5432 with relay_observer.PROJECT_REF or the direct db.PROJECT_REF.supabase.co endpoint with relay_observer. The database must be postgres. Other providers, options, admin users and transaction poolers are rejected. A database administrator should create a dedicated observer with no memberships, write or schema creation grants. Grant USAGE on the selected schema and SELECT on only the intended timestamp and visible key columns. Keep RLS enabled. To revoke, disconnect in Relay first, disable the dedicated login and revoke its grants.

Only public and relay_lab are inspected, up to 400 visible columns and 200 declared relationships. Views are metadata only. Choose an indexed timestamptz on an ordinary table. The recommended 300 seconds is a starting point. Check the expected update schedule. One active monitor per user, one-use two-minute previews, 15-minute trial or persistent monitoring. This version has deterministic freshness checks, no automatic external service discovery, independent logs or Gemini submission.
