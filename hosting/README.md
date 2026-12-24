# Relay judge deployment

The public site at https://relay-shaastra.pages.dev/?demo uses the connected dashboard in sandbox mode. Cloudflare Pages serves a bundled app and same-origin gateway. A dedicated Supabase project runs the SQL sampler every five seconds. This path does not deploy the private Python application, customer connection form or Gemini.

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
