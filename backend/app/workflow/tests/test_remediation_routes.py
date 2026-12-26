"""Tests for lean remediation HTTP routes, exports, and route safety scan."""

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.workflow import server
from backend.app.workflow.remediation.routes import get_db_path, get_planner, router


def _make_client(tmp_path: Path, planner=None) -> tuple[TestClient, Path]:
    db_path = tmp_path / "runs.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS history(id TEXT PRIMARY KEY, payload TEXT)")
        conn.execute(
            "INSERT INTO history VALUES (?, ?)",
            ("INC-AAA111", json.dumps({"id": "INC-AAA111", "status": "Supported", "proofs": []})),
        )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db_path] = lambda: db_path
    if planner is not None:
        app.dependency_overrides[get_planner] = lambda: planner
    return TestClient(app), db_path


def test_no_execute_apply_merge_or_deploy_routes_exist():
    forbidden = ("execute", "apply", "merge", "deploy")
    app = FastAPI()
    app.include_router(router)
    all_paths = [getattr(r, "path", "").lower() for r in list(app.routes) + list(server.app.routes)]
    assert all(word not in path for path in all_paths for word in forbidden), all_paths


def test_full_lifecycle_create_list_read_events_decide_export(tmp_path):
    client, _ = _make_client(tmp_path)

    # Missing planner + no explicit package -> 503
    missing_planner = client.post("/api/runs/INC-AAA111/plans", json={"status": "ready"})
    assert missing_planner.status_code == 503

    # Missing incident -> 404
    missing_inc = client.post(
        "/api/runs/INC-NOPE/plans",
        json={"status": "ready", "package": {"summary": "x"}},
    )
    assert missing_inc.status_code == 404

    # Create v1 (202)
    r1 = client.post(
        "/api/runs/INC-AAA111/plans",
        json={
            "status": "ready",
            "package": {"summary": "Restore quota to 48/s paced at 30/s <script>alert(1)</script>"},
        },
    )
    assert r1.status_code == 202
    v1 = r1.json()
    assert v1["version"] == 1
    assert v1["review_state"] == "pending_review"
    assert v1["status_url"] == f"/api/plans/{v1['plan_id']}"

    # Duplicate version -> 409
    dup = client.post(
        "/api/runs/INC-AAA111/plans",
        json={"status": "ready", "version": 1, "package": {"summary": "dup"}},
    )
    assert dup.status_code == 409

    # Create v2 (202)
    r2 = client.post(
        "/api/runs/INC-AAA111/plans",
        json={
            "status": "ready",
            "parent_plan_id": v1["plan_id"],
            "package": {"summary": "Paced 30/s drains 900 in 150 s."},
        },
    )
    assert r2.status_code == 202
    v2 = r2.json()
    assert v2["version"] == 2

    # List versions
    listed = client.get("/api/runs/INC-AAA111/plans")
    assert listed.status_code == 200
    assert [v["version"] for v in listed.json()["versions"]] == [1, 2]

    # Stale v1 approve -> 409
    stale = client.post(
        f"/api/plans/{v1['plan_id']}/decisions",
        json={"action": "approve", "expected_sha256": v1["package_sha256"]},
    )
    assert stale.status_code == 409

    # Digest mismatch -> 409
    bad_sha = client.post(
        f"/api/plans/{v2['plan_id']}/decisions",
        json={"action": "approve", "expected_sha256": "0" * 64},
    )
    assert bad_sha.status_code == 409

    # Approve latest ready v2 -> 201
    approved = client.post(
        f"/api/plans/{v2['plan_id']}/decisions",
        json={
            "action": "approve",
            "expected_sha256": v2["package_sha256"],
            "comment": "Verified offline",
        },
    )
    assert approved.status_code == 201
    assert approved.json()["review_state"] == "approved"

    # Conflicting second decision -> 409
    conflict = client.post(
        f"/api/plans/{v2['plan_id']}/decisions",
        json={"action": "reject", "expected_sha256": v2["package_sha256"]},
    )
    assert conflict.status_code == 409

    # Events derived cleanly with cursor
    ev_all = client.get(f"/api/plans/{v2['plan_id']}/events")
    assert ev_all.status_code == 200
    assert [e["event_type"] for e in ev_all.json()["events"]] == [
        "package_created",
        "decision_recorded",
    ]
    ev_after = client.get(f"/api/plans/{v2['plan_id']}/events?after=1")
    assert [e["event_type"] for e in ev_after.json()["events"]] == ["decision_recorded"]

    # JSON export matches read endpoint
    read_resp = client.get(f"/api/plans/{v2['plan_id']}")
    json_resp = client.get(f"/api/plans/{v2['plan_id']}/export/json")
    assert read_resp.status_code == 200
    assert json_resp.status_code == 200
    assert json_resp.json() == read_resp.json()
    assert json_resp.headers["content-disposition"].endswith(f'{v2["plan_id"]}.json"')

    # Markdown export escapes HTML/script text and carries matching digest & review state
    md_v1 = client.get(f"/api/plans/{v1['plan_id']}/export/md")
    assert md_v1.status_code == 200
    assert "text/markdown" in md_v1.headers["content-type"]
    assert "<script>" not in md_v1.text
    assert "&lt;script&gt;" in md_v1.text
    assert v1["package_sha256"] in md_v1.text
    assert "pending_review" in md_v1.text


@pytest.mark.parametrize("bad_action", ["execute", "apply", "merge", "deploy", "request_changes"])
def test_decision_rejects_disallowed_actions_with_422(tmp_path, bad_action):
    client, _ = _make_client(tmp_path)
    created = client.post(
        "/api/runs/INC-AAA111/plans",
        json={"status": "ready", "package": {"summary": "test"}},
    ).json()
    resp = client.post(
        f"/api/plans/{created['plan_id']}/decisions",
        json={"action": bad_action, "expected_sha256": created["package_sha256"]},
    )
    assert resp.status_code == 422


def test_blocked_plan_cannot_be_approved_and_planner_hook_works(tmp_path):
    client, _ = _make_client(
        tmp_path,
        planner=lambda run: {"status": "blocked", "summary": f"Blocked for {run['id']}"},
    )
    created = client.post("/api/runs/INC-AAA111/plans", json={}).json()
    assert created["status"] == "blocked"
    resp = client.post(
        f"/api/plans/{created['plan_id']}/decisions",
        json={"action": "approve", "expected_sha256": created["package_sha256"]},
    )
    assert resp.status_code == 409
    assert client.get("/api/plans/PLAN-MISSING").status_code == 404
    assert client.get("/api/plans/PLAN-MISSING/events").status_code == 404
    assert client.get("/api/plans/PLAN-MISSING/export/json").status_code == 404
    assert client.get("/api/plans/PLAN-MISSING/export/md").status_code == 404
    assert client.get("/api/runs/INC-MISSING/plans").status_code == 404


def test_sample_responses_fixture_has_all_five_states():
    fixture = json.loads(
        (Path(__file__).resolve().parents[1] / "remediation" / "sample_responses.json").read_text()
    )
    assert set(fixture) == {"ready", "blocked", "pending", "timeout", "version_conflict"}
    assert fixture["version_conflict"]["status_code"] == 409
    assert fixture["timeout"]["status_code"] == 503
