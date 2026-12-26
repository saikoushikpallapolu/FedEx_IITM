"""Immutable SQLite storage for versioned remediation packages and human decisions.

Intentionally lean:
- Only two tables: `plan_packages` (insert-only) and `plan_decisions` (insert-only).
- `review_state` is always derived from `plan_decisions`, never stored on `plan_packages`.
- No jobs table, no events table, no idempotency keys, no owner scoping, no auth.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

ALLOWED_ACTIONS: tuple[str, ...] = (
    "approve",
    "reject",
    "request_further_investigation",
)

_ACTION_TO_REVIEW_STATE: dict[str, str] = {
    "approve": "approved",
    "reject": "rejected",
    "request_further_investigation": "revision_requested",
}

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS plan_packages (
    plan_id        TEXT PRIMARY KEY,
    incident_id    TEXT NOT NULL,
    version        INTEGER NOT NULL,
    parent_plan_id TEXT,
    status         TEXT NOT NULL,
    report_sha256  TEXT NOT NULL,
    package_sha256 TEXT NOT NULL,
    package_json   TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    UNIQUE (incident_id, version)
);

CREATE TABLE IF NOT EXISTS plan_decisions (
    decision_id    TEXT PRIMARY KEY,
    plan_id        TEXT NOT NULL,
    version        INTEGER NOT NULL,
    package_sha256 TEXT NOT NULL,
    action         TEXT NOT NULL CHECK (action IN ('approve', 'reject', 'request_further_investigation')),
    comment        TEXT,
    created_at     TEXT NOT NULL,
    FOREIGN KEY (plan_id) REFERENCES plan_packages(plan_id)
);
"""

_PKG_COLS = (
    "plan_id",
    "incident_id",
    "version",
    "parent_plan_id",
    "status",
    "report_sha256",
    "package_sha256",
    "package_json",
    "created_at",
)

_DEC_COLS = (
    "decision_id",
    "plan_id",
    "version",
    "package_sha256",
    "action",
    "comment",
    "created_at",
)


class RepositoryError(Exception):
    """Base error for remediation repository failures."""


class ConflictError(RepositoryError):
    """Raised when an operation conflicts with stored package state (HTTP 409-style)."""


class NotFoundError(RepositoryError):
    """Raised when a referenced package does not exist (HTTP 404-style)."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_json(package: dict[str, Any] | list[Any]) -> tuple[str, str]:
    text = json.dumps(
        package,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=False,
    )
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return text, digest


@contextmanager
def _open(db: sqlite3.Connection | str | Path) -> Iterator[sqlite3.Connection]:
    if isinstance(db, sqlite3.Connection):
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(_SCHEMA_SQL)
        yield db
        return
    path = Path(db)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=4, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(_SCHEMA_SQL)
        yield conn
    finally:
        conn.close()


def init_schema(db: sqlite3.Connection | str | Path) -> None:
    """Create `plan_packages` and `plan_decisions` if they do not already exist."""
    with _open(db):
        pass


def _row_dict(cols: tuple[str, ...], row: sqlite3.Row | tuple[Any, ...]) -> dict[str, Any]:
    return dict(zip(cols, row))


def _decisions_for(conn: sqlite3.Connection, plan_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        f"SELECT {', '.join(_DEC_COLS)} FROM plan_decisions WHERE plan_id = ? ORDER BY created_at, decision_id",
        (plan_id,),
    ).fetchall()
    return [_row_dict(_DEC_COLS, r) for r in rows]


def _derive_review_state(decisions: list[dict[str, Any]]) -> str:
    if not decisions:
        return "pending_review"
    return _ACTION_TO_REVIEW_STATE[decisions[-1]["action"]]


def _hydrate_package(conn: sqlite3.Connection, row: tuple[Any, ...]) -> dict[str, Any]:
    pkg = _row_dict(_PKG_COLS, row)
    decisions = _decisions_for(conn, pkg["plan_id"])
    pkg["package"] = json.loads(pkg["package_json"])
    pkg["decisions"] = decisions
    pkg["review_state"] = _derive_review_state(decisions)
    return pkg


def save_package(
    db: sqlite3.Connection | str | Path,
    *,
    incident_id: str,
    version: int,
    status: str,
    report_sha256: str,
    package: dict[str, Any],
    parent_plan_id: str | None = None,
    plan_id: str | None = None,
) -> dict[str, Any]:
    """Insert an immutable package version storing opaque canonical JSON and its SHA-256."""
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("version must be a positive integer.")
    if not incident_id or not isinstance(incident_id, str):
        raise ValueError("incident_id must be a non-empty string.")
    if not status or not isinstance(status, str):
        raise ValueError("status must be a non-empty string.")
    if not report_sha256 or not isinstance(report_sha256, str):
        raise ValueError("report_sha256 must be a non-empty string.")
    if not isinstance(package, dict):
        raise ValueError("package must be a JSON object dict.")

    canonical, digest = _canonical_json(package)
    pid = plan_id or f"PLAN-{uuid4().hex[:12].upper()}"
    created_at = _utc_now()

    with _open(db) as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                f"INSERT INTO plan_packages ({', '.join(_PKG_COLS)}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    pid,
                    incident_id,
                    version,
                    parent_plan_id,
                    status,
                    report_sha256,
                    digest,
                    canonical,
                    created_at,
                ),
            )
            conn.execute("COMMIT")
        except sqlite3.IntegrityError as exc:
            conn.execute("ROLLBACK")
            raise ConflictError(
                f"Package already exists for incident_id={incident_id!r}, version={version}."
            ) from exc

        row = conn.execute(
            f"SELECT {', '.join(_PKG_COLS)} FROM plan_packages WHERE plan_id = ?",
            (pid,),
        ).fetchone()
        return _hydrate_package(conn, row)


def get_package(
    db: sqlite3.Connection | str | Path,
    plan_id: str,
) -> dict[str, Any] | None:
    """Return a stored package version with derived `review_state` and decisions."""
    with _open(db) as conn:
        row = conn.execute(
            f"SELECT {', '.join(_PKG_COLS)} FROM plan_packages WHERE plan_id = ?",
            (plan_id,),
        ).fetchone()
        if row is None:
            return None
        return _hydrate_package(conn, row)


def list_versions(
    db: sqlite3.Connection | str | Path,
    incident_id: str,
) -> list[dict[str, Any]]:
    """List all versions for `incident_id` ordered by version ascending."""
    with _open(db) as conn:
        rows = conn.execute(
            f"SELECT {', '.join(_PKG_COLS)} FROM plan_packages WHERE incident_id = ? ORDER BY version ASC",
            (incident_id,),
        ).fetchall()
        return [_hydrate_package(conn, r) for r in rows]


def record_decision(
    db: sqlite3.Connection | str | Path,
    *,
    plan_id: str,
    expected_sha256: str,
    action: str,
    comment: str | None = None,
) -> dict[str, Any]:
    """Record a human decision against a frozen package version.

    Enforces:
    - `action` is strictly one of `approve`, `reject`, `request_further_investigation`.
    - `expected_sha256` matches stored `package_sha256`.
    - `approve` is allowed only when `status == 'ready'` AND this is the latest version.
    - A second decision on the same package version raises `ConflictError`.
    """
    if action not in ALLOWED_ACTIONS:
        raise ValueError(
            f"Invalid decision action {action!r}; allowed: {', '.join(ALLOWED_ACTIONS)}."
        )

    decision_id = f"DEC-{uuid4().hex[:12].upper()}"
    created_at = _utc_now()

    with _open(db) as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                f"SELECT {', '.join(_PKG_COLS)} FROM plan_packages WHERE plan_id = ?",
                (plan_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Package {plan_id!r} not found.")

            pkg = _row_dict(_PKG_COLS, row)

            if expected_sha256 != pkg["package_sha256"]:
                raise ConflictError("Package digest does not match the stored version.")

            if action == "approve":
                if pkg["status"] != "ready":
                    raise ConflictError(
                        f"Cannot approve package with status {pkg['status']!r}; status must be 'ready'."
                    )
                latest_version = conn.execute(
                    "SELECT MAX(version) FROM plan_packages WHERE incident_id = ?",
                    (pkg["incident_id"],),
                ).fetchone()[0]
                if pkg["version"] != latest_version:
                    raise ConflictError(
                        f"Cannot approve stale version {pkg['version']}; latest version is {latest_version}."
                    )

            existing = conn.execute(
                "SELECT action FROM plan_decisions WHERE plan_id = ?",
                (plan_id,),
            ).fetchall()
            if existing:
                raise ConflictError(
                    f"A decision ({existing[0][0]!r}) has already been recorded for package {plan_id!r}."
                )

            conn.execute(
                f"INSERT INTO plan_decisions ({', '.join(_DEC_COLS)}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    decision_id,
                    pkg["plan_id"],
                    pkg["version"],
                    pkg["package_sha256"],
                    action,
                    comment,
                    created_at,
                ),
            )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

        dec_row = conn.execute(
            f"SELECT {', '.join(_DEC_COLS)} FROM plan_decisions WHERE decision_id = ?",
            (decision_id,),
        ).fetchone()
        decision = _row_dict(_DEC_COLS, dec_row)
        decision["review_state"] = _ACTION_TO_REVIEW_STATE[action]
        return decision
