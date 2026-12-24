-- Dedicated, empty demo database only. Set an observer password privately.
BEGIN;
CREATE SCHEMA relay_lab;
CREATE TABLE relay_lab.scans(scan_id bigint PRIMARY KEY, received_at timestamptz NOT NULL);
CREATE INDEX ON relay_lab.scans(received_at);
CREATE TABLE relay_lab.tracking_updates (
 scan_id bigint PRIMARY KEY REFERENCES relay_lab.scans, published_at timestamptz NOT NULL
);
CREATE INDEX ON relay_lab.tracking_updates(published_at);
CREATE TABLE relay_lab.control (id boolean PRIMARY KEY CHECK(id), stalled boolean NOT NULL);
INSERT INTO relay_lab.control VALUES (true,false);
CREATE ROLE relay_observer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
ALTER ROLE relay_observer SET default_transaction_read_only=on;
GRANT USAGE ON SCHEMA relay_lab TO relay_observer;
GRANT SELECT ON relay_lab.scans, relay_lab.tracking_updates TO relay_observer;
CREATE FUNCTION relay_lab.heartbeat() RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE n bigint := floor(extract(epoch from clock_timestamp())*1000);
BEGIN
 INSERT INTO relay_lab.scans VALUES (n,clock_timestamp());
 IF NOT (SELECT stalled FROM relay_lab.control WHERE id) THEN
   INSERT INTO relay_lab.tracking_updates VALUES(n,clock_timestamp());
 END IF;
 DELETE FROM relay_lab.tracking_updates WHERE published_at<now()-interval '1 hour'
 AND scan_id<>(SELECT max(scan_id) FROM relay_lab.tracking_updates);
 DELETE FROM relay_lab.scans WHERE received_at<now()-interval '1 hour'
 AND NOT EXISTS (SELECT FROM relay_lab.tracking_updates t WHERE t.scan_id=scans.scan_id);
END $$;
REVOKE ALL ON FUNCTION relay_lab.heartbeat() FROM PUBLIC;
SELECT relay_lab.heartbeat();
COMMIT;
