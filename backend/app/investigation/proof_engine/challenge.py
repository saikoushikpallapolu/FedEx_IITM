from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from backend.app.failure_modules.api_failure.contracts_stub import Evidence


class BlindChallengeResult(BaseModel):
    original_diagnosis: str | None
    challenged_diagnosis: str | None
    withheld_evidence_ids: list[str]
    changed_hypotheses: list[str]
    confidence_changes: dict[str, str]
    explanation: str


class BlindChallenge:
    def run(
        self,
        original_diagnosis: str | None,
        original_confidence: str,
        decisive_evidence_ids: list[str],
        evidence: list[Evidence],
        reevaluate: Any,
    ) -> BlindChallengeResult:
        withheld = set(decisive_evidence_ids)
        challenge_snapshot = [ev for ev in evidence if ev.id not in withheld]
        challenged_diagnosis, challenged_confidence = reevaluate(challenge_snapshot)
        changed = original_diagnosis != challenged_diagnosis
        return BlindChallengeResult(
            original_diagnosis=original_diagnosis,
            challenged_diagnosis=challenged_diagnosis,
            withheld_evidence_ids=sorted(withheld),
            changed_hypotheses=[challenged_diagnosis] if changed and challenged_diagnosis else [],
            confidence_changes={
                "original": original_confidence,
                "challenged": challenged_confidence,
            },
            explanation=(
                "Diagnosis changed after withholding decisive evidence."
                if changed
                else "Diagnosis did not change; challenge evidence was not decisive."
            ),
        )
