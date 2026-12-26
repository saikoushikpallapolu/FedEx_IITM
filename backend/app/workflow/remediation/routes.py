"""Lean HTTP routes for remediation packages, exports, and human decisions.

Backed solely by the two-table repository (`plan_packages`, `plan_decisions`):
- No execute, apply, merge, or deploy endpoint exists.
- `review_state` and `/events` are derived from the immutable package and decision rows.
- Uses lazy DB lookup and FastAPI dependencies so tests inject temporary SQLite DBs cleanly.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from .repository import (
    ConflictError,
    NotFoundError,
    get_package,
    list_versions,
    record_decision,
    save_package,
)

router = APIRouter(tags=["remediation"])

_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_FORBIDDEN_ROUTE_WORDS = ("execute", "apply", "merge", "deploy")


def get_db_path() -> Path:
    """Resolve the active SQLite file lazily (avoids circular import with server.py)."""
    from .. import server

    sid = server.visitor.get()
    return server.DB.with_name(f"{sid}.sqlite") if sid else server.DB


def get_run_record(incident_id: str, db_path: Path = Depends(get_db_path)) -> dict[str, Any] | None:
    """Read an existing saved incident report from Relay's `history` table if present."""
    if not db_path.exists():
        return None
    with closing(sqlite3.connect(db_path, timeout=4)) as conn:
        has_history = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='history'"
        ).fetchone()
        if not has_history:
            return None
        row = conn.execute("SELECT payload FROM history WHERE id = ?", (incident_id,)).fetchone()
    return json.loads(row[0]) if row else None


def _safe_filename(plan_id: str, ext: str) -> str:
    if not _SAFE_ID.fullmatch(plan_id):
        raise HTTPException(422, "Invalid plan identifier.")
    return f"{plan_id}.{ext}"


def _report_sha256(run: dict[str, Any]) -> str:
    canonical = json.dumps(run, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _export_envelope(pkg: dict[str, Any]) -> dict[str, Any]:
    return {
        "plan_id": pkg["plan_id"],
        "incident_id": pkg["incident_id"],
        "version": pkg["version"],
        "parent_plan_id": pkg["parent_plan_id"],
        "status": pkg["status"],
        "review_state": pkg["review_state"],
        "report_sha256": pkg["report_sha256"],
        "package_sha256": pkg["package_sha256"],
        "created_at": pkg["created_at"],
        "package": pkg["package"],
        "decisions": pkg["decisions"],
        "remediation_writes": 0,
    }


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _render_markdown(pkg: dict[str, Any]) -> str:
    env = _export_envelope(pkg)
    body = env["package"]
    lines = [
        f"# Relay Approval Package · {_esc(env['plan_id'])}",
        "",
        f"- **Incident:** `{_esc(env['incident_id'])}`",
        f"- **Version:** `{env['version']}`",
        f"- **Parent plan:** `{_esc(env['parent_plan_id'] or 'none')}`",
        f"- **Package status:** `{_esc(env['status'])}`",
        f"- **Review state:** `{_esc(env['review_state'])}`",
        f"- **Report SHA-256:** `{_esc(env['report_sha256'])}`",
        f"- **Package SHA-256:** `{_esc(env['package_sha256'])}`",
        f"- **Created (UTC):** `{_esc(env['created_at'])}`",
        f"- **External remediation writes:** `0`",
        "",
        "## Summary",
        "",
        _esc(body.get("summary", "No summary provided.")),
        "",
        "## Decisions",
        "",
    ]
    if env["decisions"]:
        for d in env["decisions"]:
            comment = f" — {_esc(d['comment'])}" if d.get("comment") else ""
            lines.append(
                f"- **`{_esc(d['action'])}`** at `{_esc(d['created_at'])}` "
                f"(version `{d['version']}`, digest `{_esc(d['package_sha256'][:12])}…`){comment}"
            )
    else:
        lines.append("- Pending human review. No decision recorded.")
    lines.extend(
        [
            "",
            "## Package JSON (canonical)",
            "",
            "```json",
            _esc(json.dumps(body, sort_keys=True, indent=2, ensure_ascii=False)),
            "```",
            "",
            "_Recording an approval stops the workflow. Relay never executes changes._",
        ]
    )
    return "\n".join(lines) + "\n"


def _derive_events(pkg: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = [
        {
            "seq": 1,
            "event_type": "package_created",
            "plan_id": pkg["plan_id"],
            "incident_id": pkg["incident_id"],
            "version": pkg["version"],
            "status": pkg["status"],
            "package_sha256": pkg["package_sha256"],
            "at": pkg["created_at"],
        }
    ]
    for idx, dec in enumerate(pkg["decisions"], start=2):
        events.append(
            {
                "seq": idx,
                "event_type": "decision_recorded",
                "plan_id": pkg["plan_id"],
                "decision_id": dec["decision_id"],
                "action": dec["action"],
                "review_state": pkg["review_state"],
                "package_sha256": dec["package_sha256"],
                "at": dec["created_at"],
            }
        )
    return events


class CreatePlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "blocked", "pending", "needs_evidence", "stale"] = "ready"
    version: int | None = Field(default=None, ge=1)
    parent_plan_id: str | None = Field(default=None, max_length=64)
    report_sha256: str | None = Field(default=None, min_length=1, max_length=128)
    package: dict[str, Any] | None = None


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "reject", "request_further_investigation"]
    expected_sha256: str = Field(min_length=1, max_length=128)
    comment: str | None = Field(default=None, max_length=2000)


def get_planner() -> Callable[[dict[str, Any]], dict[str, Any]] | None:
    """Optional planner hook supplied by Person 2 (not connected yet)."""
    return None


@router.post("/api/runs/{incident_id}/plans", status_code=202)
def create_plan(
    incident_id: str,
    body: CreatePlanRequest,
    response: Response,
    db_path: Path = Depends(get_db_path),
    planner: Callable[[dict[str, Any]], dict[str, Any]] | None = Depends(get_planner),
):
    if not _SAFE_ID.fullmatch(incident_id):
        raise HTTPException(422, "Invalid incident identifier.")
    run = get_run_record(incident_id, db_path)
    if run is None and body.report_sha256 is None:
        raise HTTPException(404, "Incident not found.")

    if body.package is not None:
        package_dict = body.package
        status = body.status
    elif planner is not None and run is not None:
        generated = planner(run)
        package_dict = generated
        status = str(generated.get("status", body.status))
    else:
        raise HTTPException(
            503,
            "Remediation planner is not connected yet. Supply a package payload or wait for planner integration.",
        )

    existing = list_versions(db_path, incident_id)
    next_version = (existing[-1]["version"] + 1) if existing else 1
    version = body.version if body.version is not None else next_version
    report_sha = body.report_sha256 or (_report_sha256(run) if run is not None else "")

    try:
        saved = save_package(
            db_path,
            incident_id=incident_id,
            version=version,
            status=status,
            report_sha256=report_sha,
            package=package_dict,
            parent_plan_id=body.parent_plan_id,
        )
    except ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    response.headers["Cache-Control"] = "no-store"
    return {
        "plan_id": saved["plan_id"],
        "incident_id": saved["incident_id"],
        "version": saved["version"],
        "status": saved["status"],
        "review_state": saved["review_state"],
        "package_sha256": saved["package_sha256"],
        "status_url": f"/api/plans/{saved['plan_id']}",
    }


@router.get("/api/runs/{incident_id}/plans")
def get_incident_plans(
    incident_id: str,
    response: Response,
    db_path: Path = Depends(get_db_path),
):
    if not _SAFE_ID.fullmatch(incident_id):
        raise HTTPException(422, "Invalid incident identifier.")
    versions = list_versions(db_path, incident_id)
    if not versions and get_run_record(incident_id, db_path) is None:
        raise HTTPException(404, "Incident not found.")
    response.headers["Cache-Control"] = "no-store"
    return {
        "incident_id": incident_id,
        "versions": [
            {
                "plan_id": v["plan_id"],
                "version": v["version"],
                "parent_plan_id": v["parent_plan_id"],
                "status": v["status"],
                "review_state": v["review_state"],
                "package_sha256": v["package_sha256"],
                "created_at": v["created_at"],
            }
            for v in versions
        ],
    }


@router.get("/api/plans/{plan_id}")
def read_plan(
    plan_id: str,
    response: Response,
    db_path: Path = Depends(get_db_path),
):
    if not _SAFE_ID.fullmatch(plan_id):
        raise HTTPException(422, "Invalid plan identifier.")
    pkg = get_package(db_path, plan_id)
    if pkg is None:
        raise HTTPException(404, "Plan not found.")
    response.headers["Cache-Control"] = "no-store"
    return _export_envelope(pkg)


@router.get("/api/plans/{plan_id}/events")
def read_plan_events(
    plan_id: str,
    response: Response,
    after: int = 0,
    db_path: Path = Depends(get_db_path),
):
    if not _SAFE_ID.fullmatch(plan_id):
        raise HTTPException(422, "Invalid plan identifier.")
    if after < 0:
        raise HTTPException(422, "Cursor 'after' must be non-negative.")
    pkg = get_package(db_path, plan_id)
    if pkg is None:
        raise HTTPException(404, "Plan not found.")
    all_events = _derive_events(pkg)
    events = [ev for ev in all_events if ev["seq"] > after]
    response.headers["Cache-Control"] = "no-store"
    return {
        "plan_id": plan_id,
        "events": events,
        "next_cursor": events[-1]["seq"] if events else after,
    }


@router.post("/api/plans/{plan_id}/decisions", status_code=201)
def create_decision(
    plan_id: str,
    body: DecisionRequest,
    response: Response,
    db_path: Path = Depends(get_db_path),
):
    if not _SAFE_ID.fullmatch(plan_id):
        raise HTTPException(422, "Invalid plan identifier.")
    try:
        decision = record_decision(
            db_path,
            plan_id=plan_id,
            expected_sha256=body.expected_sha256,
            action=body.action,
            comment=body.comment,
        )
    except NotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    response.headers["Cache-Control"] = "no-store"
    return decision


@router.get("/api/plans/{plan_id}/export/json")
def export_plan_json(
    plan_id: str,
    db_path: Path = Depends(get_db_path),
):
    filename = _safe_filename(plan_id, "json")
    pkg = get_package(db_path, plan_id)
    if pkg is None:
        raise HTTPException(404, "Plan not found.")
    return JSONResponse(
        content=_export_envelope(pkg),
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/api/plans/{plan_id}/export/md")
def export_plan_markdown(
    plan_id: str,
    db_path: Path = Depends(get_db_path),
):
    filename = _safe_filename(plan_id, "md")
    pkg = get_package(db_path, plan_id)
    if pkg is None:
        raise HTTPException(404, "Plan not found.")
    return PlainTextResponse(
        content=_render_markdown(pkg),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
