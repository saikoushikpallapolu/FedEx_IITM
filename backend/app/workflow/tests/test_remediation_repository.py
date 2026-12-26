"""Unit tests for the lean two-table remediation repository."""

import hashlib
import json
import sqlite3

import pytest

from backend.app.workflow.remediation import (
    ALLOWED_ACTIONS,
    ConflictError,
    NotFoundError,
    get_package,
    init_schema,
    list_versions,
    record_decision,
    save_package,
)


def _sample_package(label="v1"):
    return {"b": 2, "a": {"z": label, "k": [1, 2]}, "nested": True}


def test_schema_has_only_two_tables_and_no_review_state_column(tmp_path):
    db = tmp_path / "remediation.db"
    init_schema(db)
    conn = sqlite3.connect(db)
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert tables == {"plan_packages", "plan_decisions"}
        pkg_cols = {row[1] for row in conn.execute("PRAGMA table_info(plan_packages)").fetchall()}
        dec_cols = {row[1] for row in conn.execute("PRAGMA table_info(plan_decisions)").fetchall()}
        assert "review_state" not in pkg_cols
        assert "owner_id" not in pkg_cols
        assert "idempotency_key" not in dec_cols
    finally:
        conn.close()


def test_stores_opaque_canonical_json_and_sha256_unmodified(tmp_path):
    db = tmp_path / "remediation.db"
    payload = _sample_package()
    expected_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    expected_sha = hashlib.sha256(expected_json.encode("utf-8")).hexdigest()

    saved = save_package(
        db,
        incident_id="INC-0001",
        version=1,
        status="ready",
        report_sha256="rep-sha-1",
        package=payload,
    )
    # Mutating caller dict after save cannot alter stored payload.
    payload["a"]["z"] = "mutated"

    loaded = get_package(db, saved["plan_id"])
    assert loaded is not None
    assert loaded["package_json"] == expected_json
    assert loaded["package_sha256"] == expected_sha
    assert loaded["package"]["a"]["z"] == "v1"
    assert loaded["review_state"] == "pending_review"
    assert loaded["decisions"] == []


def test_duplicate_incident_id_and_version_rejected(tmp_path):
    db = tmp_path / "remediation.db"
    save_package(
        db,
        incident_id="INC-0001",
        version=1,
        status="ready",
        report_sha256="rep-1",
        package=_sample_package("v1"),
    )
    with pytest.raises(ConflictError):
        save_package(
            db,
            incident_id="INC-0001",
            version=1,
            status="ready",
            report_sha256="rep-1",
            package=_sample_package("dup"),
        )


def test_approve_allowed_only_when_ready_and_latest_version(tmp_path):
    db = tmp_path / "remediation.db"
    blocked = save_package(
        db,
        incident_id="INC-BLOCKED",
        version=1,
        status="blocked",
        report_sha256="rep-b",
        package=_sample_package("blocked"),
    )
    with pytest.raises(ConflictError):
        record_decision(
            db,
            plan_id=blocked["plan_id"],
            expected_sha256=blocked["package_sha256"],
            action="approve",
        )

    v1 = save_package(
        db,
        incident_id="INC-VER",
        version=1,
        status="ready",
        report_sha256="rep-v1",
        package=_sample_package("v1"),
    )
    v2 = save_package(
        db,
        incident_id="INC-VER",
        version=2,
        parent_plan_id=v1["plan_id"],
        status="ready",
        report_sha256="rep-v2",
        package=_sample_package("v2"),
    )

    # Stale v1 cannot be approved.
    with pytest.raises(ConflictError):
        record_decision(
            db,
            plan_id=v1["plan_id"],
            expected_sha256=v1["package_sha256"],
            action="approve",
        )

    # Latest ready v2 can be approved.
    dec = record_decision(
        db,
        plan_id=v2["plan_id"],
        expected_sha256=v2["package_sha256"],
        action="approve",
        comment="Looks safe",
    )
    assert dec["action"] == "approve"
    assert dec["review_state"] == "approved"

    versions = list_versions(db, "INC-VER")
    assert [v["version"] for v in versions] == [1, 2]
    assert versions[0]["review_state"] == "pending_review"
    assert versions[1]["review_state"] == "approved"
    assert versions[1]["parent_plan_id"] == v1["plan_id"]


def test_digest_mismatch_raises_conflict(tmp_path):
    db = tmp_path / "remediation.db"
    pkg = save_package(
        db,
        incident_id="INC-SHA",
        version=1,
        status="ready",
        report_sha256="rep-s",
        package=_sample_package(),
    )
    with pytest.raises(ConflictError):
        record_decision(
            db,
            plan_id=pkg["plan_id"],
            expected_sha256="0" * 64,
            action="reject",
        )


def test_second_conflicting_decision_raises_conflict(tmp_path):
    db = tmp_path / "remediation.db"
    pkg = save_package(
        db,
        incident_id="INC-CONF",
        version=1,
        status="ready",
        report_sha256="rep-c",
        package=_sample_package(),
    )
    record_decision(
        db,
        plan_id=pkg["plan_id"],
        expected_sha256=pkg["package_sha256"],
        action="approve",
    )
    with pytest.raises(ConflictError):
        record_decision(
            db,
            plan_id=pkg["plan_id"],
            expected_sha256=pkg["package_sha256"],
            action="reject",
        )
    loaded = get_package(db, pkg["plan_id"])
    assert loaded["review_state"] == "approved"
    assert len(loaded["decisions"]) == 1


def test_review_state_derived_from_decisions_not_package_row(tmp_path):
    db = tmp_path / "remediation.db"
    pkg = save_package(
        db,
        incident_id="INC-DERIVE",
        version=1,
        status="blocked",
        report_sha256="rep-d",
        package=_sample_package(),
    )
    assert get_package(db, pkg["plan_id"])["review_state"] == "pending_review"

    record_decision(
        db,
        plan_id=pkg["plan_id"],
        expected_sha256=pkg["package_sha256"],
        action="request_further_investigation",
        comment="Need capacity metrics",
    )
    loaded = get_package(db, pkg["plan_id"])
    assert loaded["status"] == "blocked"
    assert loaded["review_state"] == "revision_requested"


@pytest.mark.parametrize("bad_action", ["execute", "apply", "merge", "deploy", "request_changes", ""])
def test_only_three_allowed_actions_accepted(tmp_path, bad_action):
    db = tmp_path / "remediation.db"
    pkg = save_package(
        db,
        incident_id="INC-ACT",
        version=1,
        status="ready",
        report_sha256="rep-a",
        package=_sample_package(),
    )
    assert ALLOWED_ACTIONS == ("approve", "reject", "request_further_investigation")
    with pytest.raises(ValueError):
        record_decision(
            db,
            plan_id=pkg["plan_id"],
            expected_sha256=pkg["package_sha256"],
            action=bad_action,
        )
    # Database CHECK constraint also rejects invalid actions directly.
    conn = sqlite3.connect(db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO plan_decisions VALUES ('DEC-BAD', ?, 1, ?, ?, NULL, '2026-01-01T00:00:00+00:00')",
                (pkg["plan_id"], pkg["package_sha256"], bad_action),
            )
    finally:
        conn.close()


def test_missing_package_raises_not_found_and_connection_injection_works():
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        init_schema(conn)
        assert get_package(conn, "PLAN-MISSING") is None
        with pytest.raises(NotFoundError):
            record_decision(
                conn,
                plan_id="PLAN-MISSING",
                expected_sha256="x",
                action="reject",
            )
    finally:
        conn.close()
