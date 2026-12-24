# Relay database monitoring

The deployed site offers separate shipment sandbox and personal database routes. The default local build opens the simulator on loopback. For the public service topology and reproducible configuration see [judge deployment](../hosting/README.md).

## Run a judge demo

For the local rehearsal open [Live flow](http://127.0.0.1:5175/?demo). Select **Stall publishing** in Fault controls, wait for the incident banner, and open **Investigation map**. Select **Resume publishing** and check **Run history** after recovery. The chart shows timestamp ages in seconds. Select a node for details, or expand the graph and press Escape to collapse it.

The local rehearsal controls use the loopback origin above. The public sandbox has per-visitor controls for the synthetic feed. The local runner samples both scan and publication timestamps. When only publication timestamps are available, the chart omits the scan series. Restarting the local runner clears in-memory history.

The [hosted shipment sandbox](https://relay-shaastra.pages.dev/?demo) samples real PostgreSQL timestamps from a synthetic feed. Stall publishing, wait for the stale output report, resume and check recovery. Other visitors have independent sessions. Personal monitor reviews record a decision inside Relay.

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

## Hosted operation

The [Cloudflare Pages deployment](../hosting/README.md) serves the app, the public sandbox API and a gateway to the Python backend. Relay Core uses Supabase Auth and stores encrypted connection details in a private schema. Guest access follows the browser profile. Use a disposable test database and disconnect before clearing browser data. Render Free can sleep without traffic, pausing personal checks. The separate sandbox sampler runs on Supabase.

## Personal connection

Use the Session pooler URI on port 5432 with YOUR_READONLY_ROLE.PROJECT_REF or the direct db.PROJECT_REF.supabase.co endpoint with YOUR_READONLY_ROLE. Existing read-only roles are accepted if they pass the privilege checks. For the deployed Render service use Session pooler unless the direct endpoint has IPv4. See [Render’s Supabase connection guide](https://render.com/articles/how-to-connect-a-render-service-to-supabase-postgres). The database must be postgres. Other providers, options, admin users and transaction poolers are rejected. A database administrator should create a dedicated observer with no memberships, write or schema creation grants. Grant USAGE on the selected schema and SELECT on only the intended timestamp and visible key columns. Keep RLS enabled. To revoke, disconnect in Relay first, disable the dedicated login and revoke its grants.

Only public and relay_lab are inspected, up to 400 visible columns and 200 declared relationships. Views are metadata only. Choose an indexed timestamptz on an ordinary table. The recommended 300 seconds is a starting point. Check the expected update schedule. One active monitor per user, one-use two-minute previews, 15-minute trial or persistent monitoring. This version has deterministic freshness checks, no automatic external service discovery, independent logs or Gemini submission.
