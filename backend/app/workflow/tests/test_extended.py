import asyncio
import json
import sqlite3
from datetime import timedelta

import httpx
import pytest

from backend.app.workflow.analytics import start_batch
from backend.app.workflow.connectors import ExternalReader
from backend.app.workflow.graph import investigate
from backend.app.workflow.scenarios import simulate


def run(b):
    return asyncio.run(investigate(b.alert, b))


@pytest.mark.parametrize("code", [500, 502, 503, 504, 418])
def test_status(code):
    b = simulate("outage")
    obs = b.observations
    obs["get_api_responses"].data = {"responses": [{"http_status": code}]}
    obs["get_api_metrics"].data = {"http_status_counts": {str(code): 8}}
    r = run(b)
    if code == 418:
        assert not r["root_causes"]
        assert r["hypotheses"][0]["checks"]["get_api_responses"] == "UNKNOWN"
    else:
        assert r["status"] == "Supported"


@pytest.mark.parametrize("alias", ["qps", "rps", "outbound_rps"])
def test_alias(alias):
    b = simulate("burst")
    d = b.observations["get_api_metrics"].data
    d[alias] = d.pop("request_rate")
    b.observations["get_quota_history"].data = {"previous_limit": 10000, "limit": 10000}
    assert run(b)["status"] == "Supported"


@pytest.mark.parametrize(
    "tool,change",
    [
        ("get_provider_health", dict(total_probes=0, failed_probes=3)),
        ("get_provider_health", dict(failed_probes=True)),
        ("get_peer_consumer_health", dict(total_peers=0)),
        ("get_api_responses", dict(samples=[None, {"status_code": 503}])),
        ("get_api_metrics", dict(status_counts={"418": 5})),
    ],
)
def test_invalid_unknown(tool, change):
    b = simulate("outage")
    b.observations[tool].data.update(change)
    r = run(b)
    assert not r["root_causes"]
    assert r["hypotheses"][0]["checks"][tool] == "UNKNOWN"


def test_zero_baseline():
    b = simulate("burst")
    b.observations["get_api_metrics"].data["baseline_request_rate"] = 0
    assert run(b)["hypotheses"][0]["checks"]["get_api_metrics"] == "UNKNOWN"


@pytest.mark.parametrize("case", ["quota", "quality", "schema", "sql"])
def test_replay(case):
    r = run(simulate(case))
    replay = r["proofs"][0]["report"]["counterfactual"]
    assert replay["status"] == "PERFORMED" and replay["result"]["reproduced_mechanism"]
    assert r["timeline"] and r["manifest"]["snapshot_sha256"]


def test_sqlite_permissions_and_trace(tmp_path):
    reader = start_batch(tmp_path / "demo.db")
    with sqlite3.connect(reader.uri, uri=True) as db:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            db.execute("INSERT INTO orders VALUES(700,100)")
    r = run(reader)
    assert r["status"] == "Supported"
    assert all(e["origin"] == "trace" for e in r["graph"]["edges"])
    assert all(a["operation"] == "read" for a in r["audit"])


def test_stale_lineage_and_time_overlap():
    b = simulate()
    b.observations["get_dependencies"].data["edges"][0]["last_verified_at"] = (
        b.alert.observed_at - timedelta(hours=3)
    ).isoformat()
    assert not run(b)["root_causes"]
    b = simulate()
    ev = b.observations["get_quota_history"]
    ev.event_time = b.observations["get_recent_errors"].event_time - timedelta(
        seconds=1
    )
    ev.provenance["clock_uncertainty_ms"] = 2000
    assert not run(b)["root_causes"]


def test_novel_and_secret():
    b = simulate("unknown")
    b.observations["get_recent_errors"].data.update(
        {"customer_key_example": 20, "notes": "secret_marker"}
    )
    report = run(b)
    assert report["open_leads"] and not report["root_causes"]
    assert "secret_marker" not in json.dumps(
        report
    ) and "customer_key_example" not in json.dumps(report)


def test_http_connectors(monkeypatch):
    b = simulate("quota")
    a = b.alert
    for name in ["PROM", "LOKI", "REST"]:
        monkeypatch.setenv("RELAY_" + name + "_URL", "https://example.test")
    monkeypatch.setenv("RELAY_GITHUB_REPO", "org/demo")
    monkeypatch.setenv("RELAY_REST_TOKEN", "secret-value")

    def respond(req):
        assert req.method == "GET"
        if req.url.path == "/api/v1/query":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "result": [
                            {
                                "metric": {"field": "lag_min"},
                                "value": [a.observed_at.timestamp(), "14"],
                            }
                        ]
                    }
                },
            )
        if req.url.path.endswith("query_range"):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "result": [
                            {
                                "values": [
                                    [
                                        str(int(a.observed_at.timestamp() * 1e9)),
                                        '{"throttled":7}',
                                    ]
                                ]
                            }
                        ]
                    }
                },
            )
        if req.url.host == "api.github.com":
            assert not req.headers.get("Authorization") == "Bearer secret-value"
            return httpx.Response(
                200,
                json=[{"commit": {"committer": {"date": a.observed_at.isoformat()}}}],
            )
        assert req.headers["Authorization"] == "Bearer secret-value"
        return httpx.Response(403)

    reader = ExternalReader(a, httpx.MockTransport(respond))

    async def check():
        for tool, key in [
            ("get_metrics", "lag_min"),
            ("get_recent_errors", "throttled"),
            ("get_recent_changes", "commit_count"),
        ]:
            assert key in (await reader.read(tool, a)).data
        for t in ["delete", "get_dependencies"]:
            with pytest.raises(PermissionError):
                await reader.read(t, a)
        assert reader.audit[-1]["status"] == "denied" and "secret-value" not in str(
            reader.audit
        )

    asyncio.run(check())


def test_real_loopback_reads(monkeypatch):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from urllib.parse import parse_qs, urlsplit

    b = simulate("compound")
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def address_string(self):
            return self.client_address[0]

        def do_GET(self):
            path = urlsplit(self.path)
            tool = path.path.rsplit("/", 1)[1]
            assert parse_qs(path.query)["run"] == [b.alert.run]
            calls.append(tool)
            payload = b.observations[tool].model_dump_json().encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as svc:
        for key in ("PG_DSN", "GITHUB_REPO", "PROM_URL", "LOKI_URL", "REST_TOKEN"):
            monkeypatch.delenv("RELAY_" + key, raising=False)
        monkeypatch.setenv("RELAY_REST_URL", f"http://127.0.0.1:{svc.server_port}")
        t = Thread(target=svc.serve_forever, daemon=True)
        t.start()
        try:
            report = run(ExternalReader(b.alert))
            assert len(report["root_causes"]) == 2, report["tools"]
            assert sorted(calls) == sorted(row["tool"] for row in report["audit"])
            assert report["manifest"]["external_services"] == ["REST"]
        finally:
            svc.shutdown()
            t.join()


def test_open_prediction_and_control():
    b = simulate("unknown")
    b.observations["get_recent_errors"].data["counters"] = {"unrecognized": 45}
    b.observations["compare_runs"].data["counters"] = {"unrecognized": 0}
    r = run(b)
    assert r["open_leads"][0]["status"] == "SUPPORTS" and not r["root_causes"]


def test_postgres_readonly_contract(monkeypatch):
    import sys
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    target = simulate("sql")
    db = AsyncMock()
    db.__aenter__.return_value = db
    db.execute.return_value.fetchone.return_value = (
        "eta-transform",
        target.alert.observed_at,
        {"arithmetic_errors": 1},
    )
    connect = AsyncMock(return_value=db)
    monkeypatch.setitem(
        sys.modules,
        "psycopg",
        SimpleNamespace(AsyncConnection=SimpleNamespace(connect=connect)),
    )
    monkeypatch.setenv("RELAY_PG_DSN", "fixture")
    reader = ExternalReader(target.alert)
    value = asyncio.run(reader.read("get_query_history", target.alert))
    assert value.component == "eta-transform"
    assert "default_transaction_read_only=on" in connect.call_args.kwargs["options"]
    query, params = db.execute.call_args.args
    assert (
        query.startswith("SELECT ")
        and params[1] == target.alert.run
        and params[1] not in query
    )
