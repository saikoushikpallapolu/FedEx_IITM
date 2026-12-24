import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("psycopg")
pytest.importorskip("cryptography")
import psycopg
from fastapi.testclient import TestClient

from backend.app.workflow import connected as api
from backend.app.workflow import discovery, monitors

URI = "postgresql://relay_observer.abcdefghijklmnopqrst@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"


@pytest.mark.parametrize(
    "uri",
    [
        URI + "?options=bad",
        URI + "#x",
        URI.replace("5432", "6543"),
        URI.replace("relay_observer", "postgres"),
        URI.replace(".com", ".com.evil"),
        "https://localhost",
        URI.replace("aws-0-ap-south-1.pooler.supabase.com", "127.0.0.1"),
    ],
)
def test_reject(uri):
    with pytest.raises(ValueError):
        discovery.endpoint(uri, "secret")


def test_pasted_uri_normalizes_fields_and_preserves_host_policy():
    uri = URI.replace("@", ":p%40ss%23word@").replace(":5432", "")
    assert discovery.endpoint(uri + "?sslmode=require") == discovery.endpoint(
        URI, "p@ss#word"
    )
    with pytest.raises(ValueError):
        discovery.endpoint(uri + "?sslmode=disable")


@pytest.mark.parametrize(
    "uri",
    [
        URI.replace("relay_observer", "reporting_reader"),
        "postgresql://reporting_reader@db.abcdefghijklmnopqrst.supabase.co:5432/postgres",
    ],
)
def test_connection_accepts_existing_reader_name(uri):
    assert discovery.endpoint(uri, "secret")["user"].startswith("reporting_reader")


def test_local_sample_is_explicit_and_exact(monkeypatch):
    monkeypatch.delenv("RELAY_LOCAL_OBSERVER", raising=False)
    with pytest.raises(ValueError):
        discovery.endpoint(discovery.LAB_URI)
    monkeypatch.setenv("RELAY_LOCAL_OBSERVER", "demo")
    assert discovery.endpoint(discovery.LAB_URI) == {"local_rehearsal": True}
    for change in ["localhost", "127.0.0.2"]:
        with pytest.raises(ValueError):
            discovery.endpoint(discovery.LAB_URI.replace("127.0.0.1", change))


def test_dns():
    with (
        patch(
            "socket.getaddrinfo",
            return_value=[
                (0, 0, 0, 0, (x, 5432)) for x in ("8.8.8.8", "169.254.169.254")
            ],
        ),
        pytest.raises(ValueError),
    ):
        discovery.connect(discovery.endpoint(URI, "secret"))


def test_monitor():
    s = monitors.initial({}, {}, 30)
    now = datetime.now(UTC)
    for age in [50, 50, 50, None, 0, 0]:
        monitors.record(
            s, {}, now, None if age is None else now - timedelta(seconds=age)
        )
        if age is None:
            assert s["status"] == "No visible data"
    assert len(s["reports"]) == 1 and s["status"] == "Recovered"


def test_no_auth():
    response = TestClient(api.app).post(
        "/api/connections/preview", json={"uri": "secret"}
    )
    assert response.status_code == 401 and "secret" not in response.text


@pytest.mark.skipif(
    os.getenv("RELAY_TEST_LOCAL_PG") != "1",
    reason="needs empty disposable localhost PG17 on port 55439",
)
def test_real_postgres(monkeypatch):
    def local(user="postgres"):
        return psycopg.connect(
            host="127.0.0.1",
            port=55439,
            user=user,
            dbname="postgres",
            password=os.environ["PGPASSWORD"],
        )

    with local() as db:
        for name in ("relay_state", "relay_demo"):
            db.execute(Path(f"scripts/{name}.sql").read_text())
        db.execute(
            psycopg.sql.SQL("ALTER ROLE relay_observer PASSWORD {}").format(
                psycopg.sql.Literal(os.environ["PGPASSWORD"])
            )
        )

    def probe(params, selected=None):
        with local("relay_observer") as db:
            return discovery.inspect(db, selected)

    monkeypatch.setattr(api, "state", local)
    monkeypatch.setattr(discovery, "read", probe)
    monkeypatch.setenv("RELAY_MONITOR_KEY", api.Fernet.generate_key().decode())
    client = TestClient(api.app)
    who = ["alice"]
    api.app.dependency_overrides[api.owner] = lambda: who[0]
    try:
        path = "/api/connections"
        result = client.post(
            path + "/preview", json={"uri": URI, "password": "never-print"}
        )
        assert result.status_code == 200 and "never-print" not in result.text, (
            result.text
        )
        p = result.json()
        assert len(p["graph"]["edges"]) == 1
        selection = {
            "preview": p["preview"],
            "target": next(t["id"] for t in p["targets"] if t["label"].endswith(".published_at")),
            "seconds": 10,
        }
        row = client.post(path, json=selection).json()[0]
        assert row["status"] == "Learning", row
        assert client.post(path, json=selection).status_code == 404
        url = path + "/" + row["id"]
        who[0] = "bob"
        assert client.get(path).json() == []
        assert client.post(url + "/pause", json={}).status_code == 404
        client.delete(url)
        who[0] = "alice"

        def check():
            with local() as db:
                db.execute("UPDATE relay_private.sources SET due=now()")
            assert api.tick()
            return client.get(path).json()[0]

        with local() as db:
            db.execute(
                "UPDATE relay_lab.tracking_updates SET published_at=now()-interval '2 minutes'"
            )
        assert check()["status"] == "Late sample"
        report = check()["reports"][0]
        assert (
            client.post(
                url + "/review", json={"report": report["id"], "decision": "Approved"}
            ).json()[0]["reports"][0]["review"]
            == "Approved"
        )
        with local() as db:
            db.execute("SELECT relay_lab.heartbeat()")
        assert check()["status"] == "Verifying recovery"
        assert check()["status"] == "Recovered"
        with local() as db:
            db.execute("REVOKE SELECT ON relay_lab.tracking_updates FROM relay_observer")
            db.execute(
                "GRANT SELECT (scan_id, published_at) ON relay_lab.tracking_updates TO relay_observer"
            )
        assert check()["status"] == "Healthy"

        with local() as db:
            db.execute("GRANT INSERT ON relay_lab.scans TO relay_observer")
        assert check()["paused"]
        client.delete(url)
        assert client.get(path).json() == []
    finally:
        api.app.dependency_overrides.clear()
