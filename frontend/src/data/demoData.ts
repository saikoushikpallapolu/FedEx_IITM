import type { IncidentSummary, InvestigationReport } from '../types'

const person3Report = {
  incident_id: 'I-DEMO-1042',
  failure_domain: 'API_RATE_LIMIT',
  status: 'supported',
  root_cause: 'Provider API quota reduction',
  confidence: {
    status: 'supported/high',
    score: null,
    explanation: 'All mandatory proof gates pass, direct evidence supports the mechanism, and live external corroboration exists.',
  },
  evidence: [
    { id: 'E01', role: 'root_cause', state: 'SUPPORTS', component: 'Ingestion Worker', source: 'Synthetic metrics', observation: 'Throughput fell from 10,000 to 2,000 requests/minute.', timestamp: '2026-12-22T15:05:00Z', freshness: 'fresh', coverage: 'complete', provenance: { tool_name: 'mock_metrics', source_type: 'synthetic' } },
    { id: 'E03', role: 'root_cause', state: 'SUPPORTS', component: 'Provider API', source: 'Synthetic API log', observation: 'HTTP 429 responses were returned.', timestamp: '2026-12-22T15:04:00Z', freshness: 'fresh', coverage: 'complete', provenance: { tool_name: 'mock_responses', source_type: 'synthetic' } },
    { id: 'E05', role: 'root_cause', state: 'SUPPORTS', component: 'Provider API', source: 'Synthetic quota history', observation: 'Quota history showed a reduction.', timestamp: '2026-12-22T15:03:00Z', freshness: 'fresh', coverage: 'complete', provenance: { tool_name: 'mock_quota', source_type: 'synthetic' } },
  ],
  causal_chain: ['Provider API quota reduction', 'Shipment ingestion throughput fell from 10000 to 2000 requests/minute.'],
  dependency_path: ['Provider API', 'Ingestion Worker', 'Reporting Database'],
  proof_gates: {
    source_validity: 'PASS',
    temporal_consistency: 'PASS',
    causal_mechanism: 'PASS',
    rival_explanations: 'PASS',
    passed_gates: ['SOURCE_VALIDITY', 'TEMPORAL_CONSISTENCY', 'CAUSAL_MECHANISM', 'RIVAL_EXPLANATIONS'],
    failed_gates: [],
    unresolved_questions: [],
    supporting_evidence_ids: ['E01', 'E03', 'E05'],
    contradicting_evidence_ids: [],
    final_gate_status: 'PASS',
  },
  verification: {
    performed: true,
    method: 'deterministic_offline_verification',
    status: 'completed',
    supporting_evidence_ids: ['E03', 'E05'],
    missing_evidence: ['Provider API quota reduction'],
    warnings: [],
  },
  counterfactual: {
    status: 'PERFORMED',
    method: 'quota_retry_simulation',
    hypothesis_tested: 'Provider API quota reduction',
    evidence_ids: ['E01', 'E03', 'E05'],
    coverage: 'synthetic_local_only',
    live_corroboration_status: 'corroborated_by_live_ids',
  },
  rival_causes: [],
  missing_evidence: [],
  invalid_citations: [],
  warnings: [],
  writes_executed: 0,
} satisfies InvestigationReport

const unresolvedReport = {
  ...person3Report,
  incident_id: 'I-DEMO-1045',
  status: 'inconclusive',
  root_cause: null,
  confidence: { status: 'inconclusive', score: null, explanation: 'Competing explanations remain unresolved because database evidence is unavailable.' },
  proof_gates: {
    ...person3Report.proof_gates,
    source_validity: 'INCONCLUSIVE',
    rival_explanations: 'FAIL',
    passed_gates: ['TEMPORAL_CONSISTENCY'],
    failed_gates: ['RIVAL_EXPLANATIONS'],
    final_gate_status: 'FAIL',
  },
  rival_causes: ['Database failure', 'Source-data reduction'],
  missing_evidence: ['Database health metrics', 'Source volume history'],
  warnings: ['Synthetic fixture: this is not a live incident diagnosis.'],
} satisfies InvestigationReport

export const demoIncidents: IncidentSummary[] = [
  { id: 'I-DEMO-1042', title: 'Shipment ingestion throughput degradation', failureDomain: 'API_RATE_LIMIT', severity: 'CRITICAL', status: 'SUPPORTED', confidence: 'supported/high', lastUpdated: '2026-12-22 15:27 UTC', report: person3Report },
  { id: 'I-DEMO-1045', title: 'Reporting database write latency', failureDomain: 'DATABASE_FAILURE', severity: 'HIGH', status: 'INCONCLUSIVE', confidence: 'inconclusive', lastUpdated: '2026-12-22 14:52 UTC', report: unresolvedReport },
  { id: 'I-DEMO-1038', title: 'Provider authentication failures', failureDomain: 'AUTHENTICATION', severity: 'MEDIUM', status: 'INVESTIGATING', confidence: 'suspected/low', lastUpdated: '2026-12-22 13:18 UTC', report: { ...unresolvedReport, incident_id: 'I-DEMO-1038', root_cause: null } },
]
