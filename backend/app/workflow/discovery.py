"""Fixed probes for the isolated database monitor. Never execute client SQL."""

import hashlib
import ipaddress
import os
import re
import socket
from urllib.parse import unquote, urlsplit

import certifi
import psycopg
from psycopg import sql

LAB_URI = "postgresql://relay_observer@127.0.0.1:55439/postgres"


def endpoint(uri, password=""):
    if uri == LAB_URI and os.getenv("RELAY_LOCAL_OBSERVER") and not password:
        return {"local_rehearsal": True}
    uri = re.sub(r"\?sslmode=(?:require|verify-full)\Z", "", uri)
    if len(uri) > 2048 or re.search(r"[\s\\?#]|%(?![\da-fA-F]{2})", uri):
        raise ValueError
    u = urlsplit(uri)
    if (
        u.scheme not in ("postgres", "postgresql")
        or u.path != "/postgres"
        or u.port not in (None, 5432)
        or u.netloc.count("@") != 1
    ):
        raise ValueError
    host = u.hostname or ""
    direct = re.fullmatch(r"db\.([a-z]{20})\.supabase\.co", host)
    pool = re.fullmatch(
        r"aws-\d+-[a-z]{2}(?:-[a-z]+)+-\d+\.pooler\.supabase\.com", host
    )
    username = u.username or ""
    role, separator, ref = username.partition(".")
    if (
        not re.fullmatch(r"[a-z_][a-z0-9_-]{0,62}", role)
        or role.startswith(("pg_", "supabase_"))
        or role in {"postgres", "anon", "authenticated", "service_role", "authenticator", "dashboard_user", "pgbouncer"}
        or not (
            (direct and not separator)
            or (pool and separator and re.fullmatch(r"[a-z]{20}", ref))
        )
    ):
        raise ValueError
    if u.password and password:
        raise ValueError
    secret = password or unquote(u.password or "", errors="strict")
    if not secret or "\0" in secret or len(secret) > 512:
        raise ValueError
    return {
        "host": host,
        "user": u.username,
        "password": secret,
        "dbname": "postgres",
        "port": 5432,
    }


def connect(params):
    answers = socket.getaddrinfo(params["host"], 5432, type=socket.SOCK_STREAM)
    ips = [ipaddress.ip_address(a[4][0]) for a in answers]
    if not ips or any(
        not ip.is_global
        or ip.is_multicast
        or ip.is_reserved
        or getattr(ip, "ipv4_mapped", None)
        for ip in ips
    ):
        raise ValueError
    return psycopg.connect(
        **params,
        hostaddr=str(ips[0]),
        sslmode="verify-full",
        sslrootcert=os.getenv("RELAY_CA_FILE") or certifi.where(),
        gssencmode="disable",
        connect_timeout=5,
        prepare_threshold=None,
    )


GUARD = """
SELECT session_user=current_user
 AND current_database()='postgres' AND current_setting('transaction_read_only')='on'
 AND NOT (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls)
 AND NOT has_database_privilege(current_database(),'CREATE')
 AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid)
 AND NOT EXISTS (SELECT FROM pg_namespace n WHERE n.nspname IN ('public','relay_lab')
                 AND has_schema_privilege(n.oid,'CREATE'))
 AND NOT EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
   WHERE n.nspname IN ('public','relay_lab') AND c.relkind IN ('r','p','v','f','m')
   AND (c.relowner=r.oid OR has_table_privilege(c.oid,'DELETE,TRUNCATE,TRIGGER')
        OR has_any_column_privilege(c.oid,'INSERT,UPDATE,REFERENCES')))
FROM pg_roles r WHERE rolname=current_user
"""

CATALOG = """
SELECT c.oid,n.nspname,c.relname,c.relkind,a.attnum,a.attname,format_type(a.atttypid,a.atttypmod),
 c.relkind='r' AND a.atttypid='timestamptz'::regtype AND EXISTS
 (SELECT FROM pg_index i JOIN pg_class idx ON idx.oid=i.indexrelid
 JOIN pg_am m ON m.oid=idx.relam WHERE i.indrelid=c.oid AND i.indkey[0]=a.attnum
 AND i.indisvalid AND i.indpred IS NULL AND m.amname='btree'),
 EXISTS (SELECT FROM pg_index i WHERE i.indrelid=c.oid AND i.indisprimary AND a.attnum=ANY(i.indkey))
FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
JOIN pg_attribute a ON a.attrelid=c.oid
WHERE n.nspname IN ('public','relay_lab') AND c.relkind IN ('r','v','p')
 AND a.attnum>0 AND NOT a.attisdropped AND has_schema_privilege(n.oid,'USAGE')
 AND has_column_privilege(c.oid,a.attnum,'SELECT')
ORDER BY c.oid,a.attnum LIMIT 401
"""


def inspect(db, selected=None):
    db.execute("SET TRANSACTION READ ONLY")
    db.execute("SET LOCAL search_path=pg_catalog")
    db.execute("SET LOCAL statement_timeout='2s'")
    db.execute("SET LOCAL lock_timeout='500ms'")
    db.execute("SET LOCAL timezone='UTC'")
    if db.execute(GUARD).fetchone() != (True,):
        raise PermissionError
    tables = {}
    rows = db.execute(CATALOG).fetchall()
    if len(rows) > 400:
        raise ValueError("Limit observer scope to 400 columns")
    for oid, ns, name, kind, num, col, typ, indexed, pk in rows:
        node = tables.setdefault(
            oid, {"id": oid, "schema": ns, "name": name, "kind": kind, "columns": []}
        )
        key = hashlib.sha256(repr((oid, ns, name, num, col, typ)).encode()).hexdigest()[
            :24
        ]
        node["columns"].append(
            {"id": key, "name": col, "type": typ, "indexed": indexed, "primary": pk}
        )
    edges = []
    for src, dst, keys, refs in db.execute(
        """SELECT conrelid,confrelid,conkey,confkey FROM pg_constraint
        WHERE contype='f' AND conrelid=ANY(%s::oid[]) AND confrelid=ANY(%s::oid[])
        ORDER BY oid LIMIT 200""",
        (list(tables), list(tables)),
    ):
        visible = {(r[0], r[4]) for r in rows}
        if all((src, k) in visible for k in keys) and all(
            (dst, k) in visible for k in refs
        ):
            edges.append([src, dst])
    graph = {"nodes": list(tables.values()), "edges": edges}
    if not selected:
        return graph
    for node in graph["nodes"]:
        for column in node["columns"]:
            if column["id"] == selected and column["indexed"]:
                table = sql.Identifier(node["schema"], node["name"])
                # A SELECT takes an access-share lock and accepts a grant on
                # the target column alone. LOCK TABLE requires table-level SELECT.
                field = sql.Identifier(column["name"])
                db.execute(
                    sql.SQL("SELECT {} FROM ONLY {} LIMIT 0").format(field, table)
                )
                if db.execute(
                    "SELECT to_regclass(%s)::oid", (table.as_string(db),)
                ).fetchone() != (node["id"],):
                    raise ValueError
                query = sql.SQL("""SELECT clock_timestamp(), (SELECT {f} FROM ONLY {t}
                    WHERE {f} IS NOT NULL ORDER BY {f} DESC LIMIT 1)""").format(
                    f=field, t=table
                )
                now, last = db.execute(query).fetchone()
                return graph, now, last
    raise LookupError


def read(params, selected=None):
    if params == {"local_rehearsal": True}:
        with psycopg.connect(
            host="127.0.0.1",
            port=55439,
            user="relay_observer",
            dbname="postgres",
            password=os.environ["RELAY_LOCAL_OBSERVER"],
            connect_timeout=3,
        ) as db:
            return inspect(db, selected)
    with connect(params) as db:
        if not db.pgconn.ssl_in_use:
            raise PermissionError
        return inspect(db, selected)
