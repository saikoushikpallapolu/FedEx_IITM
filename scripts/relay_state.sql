-- Run once as the private state store owner, never on a customer database.
BEGIN;
CREATE SCHEMA relay_private;
REVOKE ALL ON SCHEMA relay_private FROM PUBLIC;
CREATE TABLE relay_private.sources (
 id text PRIMARY KEY, owner_id text NOT NULL, credential bytea NOT NULL,
 data jsonb NOT NULL, expires timestamptz, due timestamptz,
 paused boolean NOT NULL DEFAULT false
);
ALTER TABLE relay_private.sources ENABLE ROW LEVEL SECURITY;
CREATE INDEX ON relay_private.sources(owner_id);
CREATE INDEX ON relay_private.sources(due) WHERE NOT paused;
COMMIT;
