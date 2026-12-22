from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterable

from backend.app.failure_modules.api_failure.contracts_stub import Evidence, ensure_utc


class InMemoryEvidenceStore:
    def __init__(self) -> None:
        self._records: dict[str, Evidence] = {}
        self._fingerprints: dict[str, str] = {}

    def save(self, evidence: Evidence) -> bool:
        payload = json.dumps(evidence.redacted_value, sort_keys=True, default=str)
        fingerprint = hashlib.sha256(
            f"{evidence.source_ref}|{evidence.component}|{ensure_utc(evidence.event_time).isoformat()}|{payload}".encode()
        ).hexdigest()
        existing = self._fingerprints.get(fingerprint)
        if existing:
            return False
        self._fingerprints[fingerprint] = evidence.id
        self._records[evidence.id] = evidence
        return True

    def save_many(self, evidence: Iterable[Evidence]) -> list[Evidence]:
        return [item for item in evidence if self.save(item)]

    def get(self, evidence_id: str) -> Evidence | None:
        return self._records.get(evidence_id)

    def get_by_incident(self, incident_id: str) -> list[Evidence]:
        return [ev for ev in self._records.values() if ev.provenance.get("incident_id") == incident_id]

    def get_by_component(self, component: str) -> list[Evidence]:
        return [ev for ev in self._records.values() if ev.component == component]

    def filter_by_time_window(self, start: datetime, end: datetime) -> list[Evidence]:
        start, end = ensure_utc(start), ensure_utc(end)
        return [ev for ev in self._records.values() if start <= ensure_utc(ev.event_time) <= end]

    def all(self) -> list[Evidence]:
        return list(self._records.values())


class SQLiteEvidenceStore(InMemoryEvidenceStore):
    def __init__(self, db_path: str | Path = ":memory:") -> None:
        super().__init__()
        self.db_path = str(db_path)
        self._connection = sqlite3.connect(self.db_path)
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS evidence (id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE, payload TEXT NOT NULL)"
        )
        self._connection.commit()

    def save(self, evidence: Evidence) -> bool:
        payload = evidence.model_dump_json()
        redacted = evidence.model_copy(update={"redacted_value": evidence.redacted_value})
        fingerprint = hashlib.sha256(
            f"{evidence.source_ref}|{evidence.component}|{ensure_utc(evidence.event_time).isoformat()}|{payload}".encode()
        ).hexdigest()
        try:
            self._connection.execute(
                "INSERT INTO evidence(id, fingerprint, payload) VALUES (?, ?, ?)",
                (evidence.id, fingerprint, redacted.model_dump_json()),
            )
            self._connection.commit()
        except sqlite3.IntegrityError:
            return False
        self._records[evidence.id] = evidence
        self._fingerprints[fingerprint] = evidence.id
        return True

    def get(self, evidence_id: str) -> Evidence | None:
        row = self._connection.execute(
            "SELECT payload FROM evidence WHERE id = ?", (evidence_id,)
        ).fetchone()
        if not row:
            return super().get(evidence_id)
        ev = Evidence.model_validate_json(row[0])
        self._records[evidence_id] = ev
        return ev

    def all(self) -> list[Evidence]:
        rows = self._connection.execute("SELECT payload FROM evidence").fetchall()
        return [Evidence.model_validate_json(row[0]) for row in rows]
