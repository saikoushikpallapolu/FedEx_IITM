export type EvidenceState = 'SUPPORTS' | 'CONTRADICTS' | 'NEUTRAL' | 'UNKNOWN'
export type GateStatus = 'PASS' | 'FAIL' | 'INCONCLUSIVE'

export interface EvidenceItem {
  id: string
  role: 'symptom' | 'root_cause' | 'contradiction'
  state: EvidenceState
  component?: string
  source?: string
  observation?: string
  timestamp?: string
  freshness?: string
  coverage?: string
  provenance?: Record<string, unknown>
}

export interface InvestigationReport {
  incident_id: string
  failure_domain: string
  status: 'supported' | 'suspected' | 'inconclusive'
  root_cause: string | null
  confidence: { status: string; score: number | null; explanation: string }
  evidence: EvidenceItem[]
  causal_chain: string[]
  dependency_path: string[]
  proof_gates: {
    source_validity: GateStatus
    temporal_consistency: GateStatus
    causal_mechanism: GateStatus
    rival_explanations: GateStatus
    passed_gates: string[]
    failed_gates: string[]
    unresolved_questions: string[]
    supporting_evidence_ids: string[]
    contradicting_evidence_ids: string[]
    final_gate_status: GateStatus
  }
  verification: {
    performed: boolean
    method: string
    status: string
    supporting_evidence_ids?: string[]
    contradicting_evidence_ids?: string[]
    missing_evidence?: string[]
    warnings?: string[]
  }
  counterfactual: {
    status: string
    method: string
    hypothesis_tested: string
    evidence_ids: string[]
    coverage: string
    live_corroboration_status: string
  } | null
  rival_causes: string[]
  missing_evidence: string[]
  invalid_citations: string[]
  warnings: string[]
  writes_executed: number
}

export interface IncidentSummary {
  id: string
  title: string
  failureDomain: string
  severity: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'
  status: 'INVESTIGATING' | 'SUPPORTED' | 'INCONCLUSIVE' | 'RESOLVED'
  confidence: string
  lastUpdated: string
  report: InvestigationReport
}
