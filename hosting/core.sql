-- Apply once after scripts/relay_state.sql inside Relay Core only.
BEGIN;
CREATE ROLE relay_runtime LOGIN PASSWORD '__RUNTIME_PASSWORD__' CONNECTION LIMIT 12;
GRANT USAGE ON SCHEMA relay_private TO relay_runtime;
GRANT SELECT,INSERT,UPDATE,DELETE ON relay_private.sources TO relay_runtime;
CREATE POLICY runtime_sources ON relay_private.sources TO relay_runtime USING (true) WITH CHECK (true);
CREATE TABLE relay_private.gemini_budget(day date PRIMARY KEY, used int NOT NULL CHECK (used BETWEEN 1 AND 20));
GRANT SELECT,INSERT,UPDATE ON relay_private.gemini_budget TO relay_runtime;
COMMIT;
