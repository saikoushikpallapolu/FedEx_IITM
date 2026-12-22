from backend.app.investigation.proof_engine.evidence_store import InMemoryEvidenceStore, SQLiteEvidenceStore


def test_store_save_get_and_duplicate(evidence):
    store = InMemoryEvidenceStore()
    assert store.save(evidence) is True
    assert store.save(evidence) is False
    assert store.get("E1").source_ref == "synthetic:test"


def test_sqlite_store(evidence, tmp_path):
    store = SQLiteEvidenceStore(tmp_path / "proof.db")
    assert store.save(evidence) is True
    assert store.get("E1").id == "E1"
