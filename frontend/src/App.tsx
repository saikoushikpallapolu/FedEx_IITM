import { useMemo, useState } from 'react'
import {
  Activity, AlertTriangle, ArrowLeft, CheckCircle2, ChevronRight, CircleDot,
  Clock3, LayoutDashboard, Menu, Search, ShieldCheck,
  TableProperties, UserCheck, XCircle,
} from 'lucide-react'
import { Bar, BarChart, CartesianGrid, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis, Cell } from 'recharts'
import { Background, Controls, ReactFlow } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import './index.css'
import { demoIncidents } from './data/demoData'
import { api } from './services/api'
import type { EvidenceItem, GateStatus, IncidentSummary, InvestigationReport } from './types'

type Page = 'overview' | 'investigation' | 'trace' | 'review'

const gateLabels: Record<keyof InvestigationReport['proof_gates'], string> = {
  source_validity: 'Source validity',
  temporal_consistency: 'Temporal consistency',
  causal_mechanism: 'Causal mechanism',
  rival_explanations: 'Rival explanations',
  passed_gates: 'Passed gates',
  failed_gates: 'Failed gates',
  unresolved_questions: 'Unresolved questions',
  supporting_evidence_ids: 'Supporting IDs',
  contradicting_evidence_ids: 'Contradicting IDs',
  final_gate_status: 'Final gate status',
}

function StatusPill({ value }: { value: string }) {
  const normalized = value.toUpperCase()
  const tone = normalized.includes('PASS') || normalized.includes('SUPPORTED') || normalized.includes('SUPPORTED/HIGH') || normalized === 'RESOLVED'
    ? 'green' : normalized.includes('FAIL') || normalized.includes('CRITICAL')
      ? 'red' : normalized.includes('UNKNOWN') || normalized.includes('INCONCLUSIVE') || normalized.includes('MEDIUM')
        ? 'amber' : 'grey'
  return <span className={`pill ${tone}`}>{value.replaceAll('_', ' ')}</span>
}

function DemoBadge() {
  return api.isDemoMode() ? <span className="demo-badge">DEMO / SYNTHETIC DATA</span> : null
}

function Sidebar({ page, setPage }: { page: Page; setPage: (page: Page) => void }) {
  const [open, setOpen] = useState(false)
  const items = [
    { id: 'overview' as Page, label: 'Overview', icon: LayoutDashboard },
    { id: 'investigation' as Page, label: 'Investigation', icon: Activity },
    { id: 'trace' as Page, label: 'Investigation trace', icon: TableProperties },
    { id: 'review' as Page, label: 'Human review', icon: UserCheck },
  ]
  return (
    <>
      <button className="mobile-menu" aria-label="Open navigation" onClick={() => setOpen(!open)}><Menu size={20} /></button>
      <aside className={`sidebar ${open ? 'open' : ''}`}>
        <div className="brand"><div className="brand-mark">R</div><div><strong>RELAY</strong><span>Incident Operations</span></div></div>
        <nav>
          {items.map(({ id, label, icon: Icon }) => (
            <button key={id} className={page === id ? 'active' : ''} onClick={() => { setPage(id); setOpen(false) }}>
              <Icon size={18} /><span>{label}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-footer"><div className="avatar">AR</div><div><strong>Alex Rivera</strong><span>Incident responder</span></div></div>
      </aside>
    </>
  )
}

function Header({ title, incident }: { title: string; incident?: IncidentSummary }) {
  return (
    <header className="topbar">
      <div><h1>{title}</h1>{incident && <p>{incident.id} · {incident.failureDomain}</p>}</div>
      <div className="topbar-actions"><DemoBadge /><button className="icon-button" aria-label="Search"><Search size={18} /></button><div className="avatar small">AR</div></div>
    </header>
  )
}

function MetricCard({ label, value, icon: Icon, tone }: { label: string; value: number | string; icon: typeof Activity; tone: string }) {
  return <article className="metric-card"><div className={`metric-icon ${tone}`}><Icon size={20} /></div><div><span>{label}</span><strong>{value}</strong></div></article>
}

function Overview({ onOpen }: { onOpen: (incident: IncidentSummary) => void }) {
  const [query, setQuery] = useState('')
  const [domain, setDomain] = useState('ALL')
  const [sortAsc, setSortAsc] = useState(true)
  const filtered = useMemo(() => {
    const items = demoIncidents.filter((item) =>
      (domain === 'ALL' || item.failureDomain === domain) &&
      `${item.id} ${item.title} ${item.status}`.toLowerCase().includes(query.toLowerCase()),
    )
    return [...items].sort((a, b) => sortAsc ? a.id.localeCompare(b.id) : b.id.localeCompare(a.id))
  }, [query, domain, sortAsc])
  const severityData = [
    { name: 'Critical', value: 1, fill: '#dc2626' },
    { name: 'High', value: 1, fill: '#d97706' },
    { name: 'Medium', value: 1, fill: '#64748b' },
  ]
  const domainData = [
    { name: 'API', value: 1 },
    { name: 'Database', value: 1 },
    { name: 'Auth', value: 1 },
  ]
  return (
    <main className="content">
      <Header title="Operations overview" />
      <div className="page-body">
        <div className="metrics-grid">
          <MetricCard label="Total incidents" value="3" icon={Activity} tone="blue" />
          <MetricCard label="Active investigations" value="2" icon={Clock3} tone="amber" />
          <MetricCard label="Critical incidents" value="1" icon={AlertTriangle} tone="red" />
          <MetricCard label="Supported root causes" value="1" icon={ShieldCheck} tone="green" />
        </div>
        <section className="chart-grid">
          <article className="panel"><div className="panel-head"><div><span className="eyebrow">RISK PROFILE</span><h2>Incident severity</h2></div></div><div className="chart"><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={severityData} dataKey="value" nameKey="name" innerRadius={58} outerRadius={82} paddingAngle={3}>{severityData.map((entry) => <Cell key={entry.name} fill={entry.fill} />)}</Pie><Tooltip /></PieChart></ResponsiveContainer></div></article>
          <article className="panel"><div className="panel-head"><div><span className="eyebrow">FAILURE DOMAINS</span><h2>Distribution</h2></div></div><div className="chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={domainData}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="name" tickLine={false} axisLine={false} /><YAxis allowDecimals={false} tickLine={false} axisLine={false} /><Tooltip /><Bar dataKey="value" fill="#2563eb" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div></article>
        </section>
        <section className="panel table-panel">
          <div className="panel-head"><div><span className="eyebrow">RECENT ACTIVITY</span><h2>Incidents</h2></div></div>
          <div className="table-toolbar"><div className="search-box"><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search incidents" /></div><select value={domain} onChange={(event) => setDomain(event.target.value)}><option>ALL</option><option>API_RATE_LIMIT</option><option>DATABASE_FAILURE</option><option>AUTHENTICATION</option></select></div>
          <div className="table-wrap"><table><thead><tr><th>Incident</th><th>Failure domain</th><th>Severity</th><th>Status</th><th>Confidence</th><th><button className="sort-button" onClick={() => setSortAsc(!sortAsc)}>Last updated {sortAsc ? '↑' : '↓'}</button></th><th></th></tr></thead><tbody>{filtered.map((item) => <tr key={item.id} onClick={() => onOpen(item)}><td><strong>{item.id}</strong><span className="table-subtitle">{item.title}</span></td><td>{item.failureDomain}</td><td><StatusPill value={item.severity} /></td><td><StatusPill value={item.status} /></td><td>{item.confidence}</td><td>{item.lastUpdated}</td><td><ChevronRight size={17} /></td></tr>)}</tbody></table></div>
        </section>
      </div>
    </main>
  )
}

function Workflow({ report }: { report: InvestigationReport }) {
  const stages = ['Live signal', 'Triage', 'Scope', 'Proof loop', 'Diagnosis']
  return <section className="workflow"><div className="section-head"><div><span className="eyebrow">INVESTIGATION WORKFLOW</span><h2>Progress</h2></div></div><div className="workflow-track">{stages.map((stage, index) => { const failed = index === 4 && report.status === 'inconclusive'; const running = index === 3 && report.status === 'inconclusive'; return <div className="workflow-stage" key={stage}><div className={`stage-dot ${failed ? 'failed' : running ? 'running' : index < 4 ? 'complete' : 'complete'}`}>{failed ? <XCircle size={15} /> : running ? <CircleDot size={15} /> : <CheckCircle2 size={15} />}</div><span>{stage}</span>{index < 4 && <div className={`stage-line ${failed ? '' : 'complete'}`} />}</div>})}</div></section>
}

function DependencyView({ report }: { report: InvestigationReport }) {
  const nodes = ['Provider API', 'Shipment API', 'Ingestion Worker', 'Reporting Database', 'Dashboard'].filter((node) =>
    report.dependency_path.includes(node) || node === 'Provider API' || node === 'Ingestion Worker',
  )
  const flowNodes = nodes.map((node, index) => ({
    id: node,
    position: { x: 40 + index * 180, y: index % 2 ? 170 : 75 },
    data: { label: node },
    style: {
      border: report.root_cause && report.dependency_path.includes(node) ? '2px solid #2563eb' : '1px solid #cbd5e1',
      borderRadius: 8,
      background: '#fff',
      color: '#0f172a',
      width: 150,
      fontSize: 12,
      fontWeight: 700,
      boxShadow: '0 2px 8px rgba(15,23,42,.08)',
    },
  }))
  const edges = nodes.slice(0, -1).map((node, index) => ({
    id: `edge-${index}`,
    source: node,
    target: nodes[index + 1],
    animated: false,
    style: { stroke: report.dependency_path.includes(node) ? '#2563eb' : '#94a3b8', strokeWidth: report.dependency_path.includes(node) ? 2 : 1 },
  }))
  return <div className="graph-wrap"><ReactFlow nodes={flowNodes} edges={edges} fitView minZoom={0.4}><Background /><Controls /></ReactFlow></div>
}

function Investigation({ incident, onBack }: { incident: IncidentSummary; onBack: () => void }) {
  const report = incident.report
  const [selectedEvidence, setSelectedEvidence] = useState<EvidenceItem | null>(null)
  return (
    <main className="content">
      <Header title="Incident investigation" incident={incident} />
      <div className="page-body">
        <button className="back-button" onClick={onBack}><ArrowLeft size={16} /> Back to overview</button>
        <section className="incident-summary">
          <div><span className="eyebrow">INCIDENT SUMMARY</span><h2>{incident.title}</h2><div className="summary-meta"><StatusPill value={incident.severity} /><StatusPill value={report.status} /><span>{report.failure_domain}</span></div></div>
          <div className="root-cause-box"><span>Root cause</span><strong>{report.root_cause ?? 'Not established'}</strong><div><ShieldCheck size={15} /> Confidence: {report.confidence.status}</div></div>
        </section>
        <Workflow report={report} />
        <section className="analysis-grid">
          <article className="panel"><div className="panel-head"><div><span className="eyebrow">ROOT CAUSE ANALYSIS</span><h2>Proposed diagnosis</h2></div><StatusPill value={report.confidence.status} /></div><div className="diagnosis"><strong>{report.root_cause ?? 'Diagnosis not established'}</strong><p>{report.confidence.explanation}</p><div className="causal-chain">{report.causal_chain.map((item, index) => <div key={item}><span>{index + 1}</span><p>{item}</p></div>)}</div></div></article>
          <article className="panel"><div className="panel-head"><div><span className="eyebrow">UNCERTAINTY</span><h2>Rivals & gaps</h2></div></div><div className="uncertainty"><div><span>Rival explanations</span><strong>{report.rival_causes.length || 'None unresolved'}</strong>{report.rival_causes.map((item) => <p key={item}>{item}</p>)}</div><div><span>Missing evidence</span><strong>{report.missing_evidence.length}</strong>{report.missing_evidence.map((item) => <p key={item}>{item}</p>)}</div></div></article>
        </section>
        <section className="panel evidence-panel"><div className="panel-head"><div><span className="eyebrow">EVIDENCE EXPLORER</span><h2>Traceable observations</h2></div></div><div className="table-wrap"><table><thead><tr><th>Evidence ID</th><th>Component</th><th>Source / observation</th><th>Timestamp</th><th>State</th></tr></thead><tbody>{report.evidence.map((item) => <tr key={item.id} onClick={() => setSelectedEvidence(item)}><td><strong>{item.id}</strong></td><td>{item.component}</td><td><strong>{item.source}</strong><span className="table-subtitle">{item.observation}</span></td><td>{item.timestamp?.replace('T', ' ').replace('Z', ' UTC')}</td><td><StatusPill value={item.state} /></td></tr>)}</tbody></table></div>{selectedEvidence && <div className="drawer"><div className="drawer-head"><div><span className="eyebrow">EVIDENCE DETAIL</span><h3>{selectedEvidence.id}</h3></div><button onClick={() => setSelectedEvidence(null)}>×</button></div><dl><div><dt>Component</dt><dd>{selectedEvidence.component}</dd></div><div><dt>Source</dt><dd>{selectedEvidence.source}</dd></div><div><dt>Freshness</dt><dd>{selectedEvidence.freshness}</dd></div><div><dt>Coverage</dt><dd>{selectedEvidence.coverage}</dd></div><div><dt>Provenance</dt><dd>{JSON.stringify(selectedEvidence.provenance)}</dd></div></dl></div>}</section>
        <section className="panel graph-panel"><div className="panel-head"><div><span className="eyebrow">DEPENDENCY GRAPH</span><h2>Component relationships</h2></div><div className="graph-legend"><span><i className="confirmed" /> Confirmed</span><span><i className="assumed" /> Assumed</span></div></div><DependencyView report={report} /></section>
        <section className="proof-grid">
          {(['source_validity', 'temporal_consistency', 'causal_mechanism', 'rival_explanations'] as (keyof InvestigationReport['proof_gates'])[]).map((key) => {
            const status = report.proof_gates[key] as GateStatus
            return <article className="panel gate-card" key={key}><div className="gate-top"><span>{gateLabels[key]}</span><StatusPill value={status} /></div><p>{status === 'PASS' ? 'Required evidence and conditions validated.' : status === 'FAIL' ? 'This gate failed deterministic validation.' : 'Evidence remains insufficient or unresolved.'}</p></article>
          })}
        </section>
        <section className="detail-grid">
          <article className="panel"><div className="panel-head"><div><span className="eyebrow">INDEPENDENT VERIFICATION</span><h2>Verification result</h2></div><StatusPill value={report.verification.status} /></div><dl className="detail-list"><div><dt>Performed</dt><dd>{report.verification.performed ? 'Yes' : 'No'}</dd></div><div><dt>Method</dt><dd>{report.verification.method}</dd></div><div><dt>Supporting evidence</dt><dd>{report.verification.supporting_evidence_ids?.join(', ') || 'None'}</dd></div><div><dt>Missing evidence</dt><dd>{report.verification.missing_evidence?.join(', ') || 'None'}</dd></div></dl></article>
          <article className="panel"><div className="panel-head"><div><span className="eyebrow">COUNTERFACTUAL TESTING</span><h2>Synthetic verification</h2></div></div>{report.counterfactual ? <dl className="detail-list"><div><dt>Status</dt><dd>{report.counterfactual.status}</dd></div><div><dt>Method</dt><dd>{report.counterfactual.method}</dd></div><div><dt>Coverage</dt><dd>{report.counterfactual.coverage.replaceAll('_', ' ')}</dd></div><div><dt>Live corroboration</dt><dd>{report.counterfactual.live_corroboration_status.replaceAll('_', ' ')}</dd></div></dl> : <p className="empty-text">No counterfactual test was performed.</p>}<div className="notice">Synthetic/local-only testing establishes mechanism plausibility, not live causation.</div></article>
        </section>
      </div>
    </main>
  )
}

function Trace({ incident }: { incident: IncidentSummary }) {
  const entries = [
    ['15:03 UTC', 'Hypotheses generated', 'Quota reduction, dashboard regression, database failure, source-data reduction'],
    ['15:04 UTC', 'Evidence collected', 'HTTP 429 and quota history observations retrieved'],
    ['15:06 UTC', 'Evidence evaluation', 'Provider API quota hypothesis received supporting observations'],
    ['15:08 UTC', 'Independent verification', incident.report.verification.method],
    ['15:10 UTC', 'Proof gate evaluation', incident.report.proof_gates.final_gate_status],
  ]
  return <main className="content"><Header title="Investigation trace" incident={incident} /><div className="page-body"><section className="panel trace-panel"><div className="panel-head"><div><span className="eyebrow">CHRONOLOGICAL AUDIT</span><h2>Investigation decisions</h2></div></div><div className="trace-list">{entries.map(([time, title, detail], index) => <div className="trace-row" key={title}><div className="trace-marker"><span>{index + 1}</span></div><time>{time}</time><div><strong>{title}</strong><p>{detail}</p></div></div>)}</div></section></div></main>
}

function Review({ incident }: { incident: IncidentSummary }) {
  const [decision, setDecision] = useState('requiring-investigation')
  const [note, setNote] = useState('')
  const [saved, setSaved] = useState(false)
  return <main className="content"><Header title="Human review" incident={incident} /><div className="page-body"><section className="review-grid"><article className="panel"><div className="panel-head"><div><span className="eyebrow">PROPOSED DECISION</span><h2>{incident.report.root_cause ?? 'No established diagnosis'}</h2></div></div><div className="review-evidence"><h3>Supporting evidence</h3>{incident.report.evidence.filter((item) => item.state === 'SUPPORTS').map((item) => <div key={item.id}><CheckCircle2 size={16} /><span><strong>{item.id}</strong> {item.observation}</span></div>)}<h3>Contradicting evidence</h3>{incident.report.evidence.filter((item) => item.state === 'CONTRADICTS').length ? incident.report.evidence.filter((item) => item.state === 'CONTRADICTS').map((item) => <p key={item.id}>{item.id}</p>) : <p className="muted">No contradictory evidence in this fixture.</p>}</div></article><article className="panel"><div className="panel-head"><div><span className="eyebrow">AUTHORIZATION</span><h2>Reviewer decision</h2></div></div><label>Decision<select value={decision} onChange={(event) => setDecision(event.target.value)}><option value="accepted">Accept diagnosis</option><option value="rejected">Reject diagnosis</option><option value="requiring-investigation">Require further investigation</option></select></label><label>Review note<textarea value={note} onChange={(event) => setNote(event.target.value)} placeholder="Document the evidence reviewed and rationale." /></label><button className="primary-button" onClick={() => setSaved(true)}>Submit review</button>{saved && <p className="saved"><CheckCircle2 size={16} /> Frontend review recorded locally. No infrastructure action was executed.</p>}</article></section></div></main>
}

export default function App() {
  const [page, setPage] = useState<Page>('overview')
  const [incident, setIncident] = useState(demoIncidents[0])
  const openIncident = (item: IncidentSummary) => { setIncident(item); setPage('investigation') }
  return <div className="app-shell"><Sidebar page={page} setPage={setPage} /><div className="main-shell">{page === 'overview' && <Overview onOpen={openIncident} />}{page === 'investigation' && <Investigation incident={incident} onBack={() => setPage('overview')} />}{page === 'trace' && <Trace incident={incident} />}{page === 'review' && <Review incident={incident} />}</div></div>
}
