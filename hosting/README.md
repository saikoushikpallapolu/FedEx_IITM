# Relay judge deployment

The public site at https://relay-shaastra.pages.dev/?demo uses the connected dashboard in sandbox mode. Cloudflare Pages serves a bundled app and same-origin gateway. A dedicated Supabase project runs the SQL sampler every five seconds. The home screen also links to /?simulator and /?connect. These use the Render Python service through Pages. Simulator history is ephemeral and scoped to a browser. Public Gemini use is limited to 20 investigations per UTC day. Select Local when the quota is exhausted.

Run backend.app.workflow.hosted:app with a single Uvicorn process, requirements.lock and requirements-postgres.txt. Configure /etc/secrets/relay.json privately with GATEWAY, GOOGLE_API_KEY, RELAY_STATE_DSN (verify-full, sslrootcert=system replaced with hosting/supabase.crt), RELAY_MONITOR_KEY (Fernet), RELAY_AUTH_URL, RELAY_PUBLISHABLE_KEY and RELAY_WEB_ORIGIN. Use scripts/relay_state.sql then hosting/core.sql with a fresh runtime password in a separate Core project. Enable Supabase anonymous Auth for browser guests. Keep GATEWAY in Pages production secrets as well. Set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY before building and update the CSP and upstream in pages.mjs for other hosts. Render Free can sleep after 15 minutes without traffic, pausing personal monitoring. The scheduled shipment sandbox stays independent.

A random HttpOnly session cookie scopes the synthetic stream. After 20 minutes without a read, the database deletes the session and its records. There is a global limit of 80 sessions. The sampler and gateway handle synthetic data only. Protect the project against public abuse with request limits before a larger launch. Separate browser profiles have separate controls. Tabs in one profile share a session.

To reproduce in a new isolated project, use hosting/judge.sql once, replacing the placeholder privately with a new high-entropy gateway token. Never commit the substituted script. Set PROOF and PUBLISHABLE as encrypted Pages production secrets for that project. Set the Supabase project hostname in hosting/pages.mjs. Use identical fail-closed settings for preview and production. Do not expose any admin credentials.

From the repository root with Node 24, frontend dependencies installed, and an authorized Cloudflare CLI:

```sh
VITE_RELAY_API=same-origin npm --prefix frontend run build
mkdir -p .relay
python3 hosting/pack.py
cf pages deployments create relay-shaastra --branch main --manifest '{}' --worker-js .relay/_worker.js
```

Verify two sessions, stall only one, observe two late samples, resume and verify two fresh samples and an exportable historical incident. Check the cron job if the dashboard says worker overdue. To decommission, disable public access first, let sessions expire, then run `select cron.unschedule('relay-shipment-sampler');` in the isolated project.
