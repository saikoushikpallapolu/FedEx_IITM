from datetime import timedelta

from backend.app.investigation.proof_engine.evidence_validator import EvidenceValidator


def test_valid_citation(evidence):
    report = EvidenceValidator().validate_sources(["E1"], [evidence], "api")
    assert report.valid is True


def test_invalid_citation(evidence):
    report = EvidenceValidator().validate_sources(["invented"], [evidence], "api")
    assert "invented" in report.invalid_citations


def test_missing_source_and_utc_order(evidence):
    no_source = evidence.model_copy(update={"source_ref": "", "captured_at": evidence.captured_at + timedelta(seconds=1)})
    report = EvidenceValidator().validate_sources(["E1"], [no_source], "api")
    assert "E1" in report.missing_sources
    earlier = evidence.model_copy(update={"event_time": evidence.event_time - timedelta(minutes=1)})
    later = evidence
    assert EvidenceValidator().validate_temporal_order(earlier, later)[0] is True
