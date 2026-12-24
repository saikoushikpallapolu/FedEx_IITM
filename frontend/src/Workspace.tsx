import InvestigationMap from './InvestigationMap'
import {
  AgentFlow,
  Responses,
  type Visit,
  type ModelCall,
  type Review,
} from './AgentFlow'
import Live from './Live'
import { useState, useEffect, useRef } from 'react'
import {
  Radio,
  Activity,
  ArrowRight,
  Box,
  Boxes,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  Clock3,
  CloudOff,
  Download,
  FlaskConical,
  History,
  Layers,
  MapPin,
  PackageCheck,
  Play,
  Route,
  ScanLine,
  Search,
  ShieldCheck,
  Timer,
  TriangleAlert,
  Upload,
  X,
  Workflow,
  Zap,
} from 'lucide-react'
import './workspace.css'
type Setup = {
  hubs: Record<string, string>
  scenarios: Record<string, [string, string, string]>
  gemini: boolean
  tools: Record<string, string>
  books: {
    domain: string
    title: string
    effect: string
    tools: string[]
    rival: string
  }[]
}
type Book = Setup['books'][number]
const guides: Record<string, string> = {
  quota:
    'Look for a lower quota and HTTP 429 responses while demand stays at or below baseline but above the new limit. Check other consumers and rule out excessive retries.',
  burst:
    'Look for HTTP 429 responses as demand climbs above baseline and the unchanged quota. Check that retries have not doubled the traffic.',
  outage:
    'Check for HTTP 500, 502, 503 or 504 responses, failed provider probes and failures affecting other consumers. A single failing client is weaker evidence.',
  pipeline:
    'Look for missed starts and queued jobs while worker capacity remains stable or grows.',
  schema:
    'Compare schema versions for a removed required field. Check that individual scans still carry their scan IDs.',
  sql: 'Check whether arithmetic errors coincide with failed transformations while the input schema stays compatible.',
  cloud:
    'Look for regional errors across multiple zones and verify that access requests were not denied.',
  auth: 'Match expired keys and denied requests to HTTP 401 responses. Check whether provider probes and other consumers remain healthy.',
  infra:
    'Look for a drop in worker count and pending tasks. Verify that scheduled jobs started on time.',
  quality:
    'Look for duplicate events and rejected rows while the schema remains compatible.',
  code: 'Compare exceptions on the old and new releases. Check that only the new version crashes and worker capacity has not fallen.',
}
function exampleFor(b: Book) {
  if (b.domain === 'API')
    return b.tools.includes('get_provider_health')
      ? 'outage'
      : b.tools.includes('get_peer_consumer_health')
        ? 'quota'
        : 'burst'
  return (
    (
      {
        GCP: 'cloud',
        Access: 'auth',
        Infrastructure: 'infra',
        'Data quality': 'quality',
        Application: 'code',
      } as Record<string, string>
    )[b.domain] ?? b.domain.toLowerCase()
  )
}
type Summary = {
  id: string
  created_at: string
  source: string
  alert: {
    site: string
    signal: string
    threshold_min: number
    component: string
  }
  severity: string
  status: string
  root_causes: string[]
  affected_updates: number | null
  lag: number | null
  failure_domains: string[]
  usage: {
    elapsed_ms: number
    rounds: number
    tool_calls: number
    model_calls: number
    tokens: number | null
    mode: string
    models: ModelCall[]
  }
}
type Observation = {
  id: string
  label: string
  event_time: string
  component: string
  source_ref: string
  redacted_value: Record<string, unknown>
  availability: string
  freshness: string
  coverage: string
}
type Proof = {
  key: string
  title: string
  domain: string
  effect: string
  rival: string
  ordered_ids: string[]
  report: {
    counterfactual?: {status:string; method:string; result:Record<string,unknown>; limitations:string[]}
    root_cause: string | null
    confidence: { status: string; explanation: string }
    dependency_path: string[]
    proof_gates: {
      source_validity: string
      temporal_consistency: string
      causal_mechanism: string
      rival_explanations: string
      unresolved_questions: string[]
      supporting_evidence_ids: string[]
    }
    verification: Review & { method: string; recommended_checks: string[] }
  }
}
type Result = Summary & {
  timeline?: {ids:string[]; component:string; role:string; at:string; captured_at:string; delay_ms:number; uncertainty_ms:number; overlaps:string[]; tool:string}[]
  open_leads?: {title:string; test:string; ids:string[]; status:string}[]
  audit?: {source?:string; tool:string; status:string}[]
  execution?: Visit[]
  proofs: Proof[]
  missing: string[]
  warnings: string[]
  unexplained: string[]
  trace: {
    step: string
    detail: string
    elapsed_ms: number
    evidence_ids: string[]
  }[]
  evidence: Observation[]
  tools: {
    label: string
    tool: string
    status: string
    ms: number
    round: number
    evidence_id: string | null
  }[]
  hypotheses: {
    key: string
    title: string
    rival: string
    state: string
    checks: Record<string, string>
  }[]
  stop_reason: string
  graph: { edges: { source: string; target: string; status: string; origin?:string; last_verified_at?:string }[] }
  reviews?: { decision: string; at: string }[]
}
type Sim = {
  scenario: string
  site: string
  withhold: boolean
  volume: number
  gemini: boolean
}
const initial: Sim = {
  scenario: 'quota',
  site: 'MEM',
  withhold: false,
  volume: 1840,
  gemini: false,
}
const clock = (t: string) => new Date(t).toISOString().slice(11, 19) + ' UTC'
function fact(ev: Observation, live: boolean) {
  const unit = live ? ' per second' : ' per minute'
  const v = ev.redacted_value
  const n = (key: string) =>
    typeof v[key] === 'number' ? fmt(v[key] as number) : '—'
  if ('current_quota' in v)
    return (
      'API quota changed from ' +
      n('previous_quota') +
      ' to ' +
      n('current_quota') +
      unit
    )
  if ('lag_min' in v)
    return (
      'Freshness lag reached ' +
      n('lag_min') +
      ' min across ' +
      n('affected_updates') +
      ' updates'
    )
  if ('workers_after' in v)
    return (
      'Worker count changed from ' +
      n('workers_before') +
      ' to ' +
      n('workers_after')
    )
  if ('request_rate' in v)
    return (
      'Demand changed from ' +
      n('baseline_request_rate') +
      ' to ' +
      n('request_rate') +
      unit
    )
  if ('version_after' in v)
    return (
      'Worker release changed from v' +
      n('version_before') +
      ' to v' +
      n('version_after')
    )
  const errors: Record<string, string> = {
    throttled: 'requests throttled (HTTP 429)',
    rejected_auth: 'authorization failures',
    service_errors: 'server errors',
    stalled_runs: 'stalled imports',
    missing_fields: 'required fields missing',
    query_errors: 'query errors',
    cloud_timeouts: 'cloud timeouts',
    evictions: 'worker evictions',
    invalid_records: 'invalid events',
    crashes: 'worker crashes',
  }
  const values = Object.entries(v)
    .filter(([, x]) => typeof x === 'number' && x > 0)
    .map(([k]) => n(k) + ' ' + (errors[k] || human(k)))
  return values.join(' · ') || ev.label
}
const human = (s: string) => s.replaceAll('_', ' ').replaceAll('-', ' ')
const fmt = (v: number | null) =>
  v == null ? 'Unknown' : v.toLocaleString('en-US')
const labels: Record<string, string> = {
  'scan-feed': 'Scan feed',
  'scan-contract': 'Scan contract',
  'worker-release': 'Worker release',
  'publisher-identity': 'Publisher identity',
  'import-scheduler': 'Import scheduler',
  'eta-transform': 'ETA calculation',
  'regional-queue': 'Regional queue',
  'scan-validation': 'Scan validation',
  'worker-pool': 'Worker pool',
  'scan-ingest': 'Scan ingestion',
  'tracking-view': 'Shipment tracking',
  'delivery-estimates': 'Delivery estimates',
  'customer-notifications': 'Notifications',
}
const titles: Record<string, string> = {
  data_lag: 'Sales dashboard refresh delay',
  tracking_lag: 'Shipment tracking delay',
  missing_scans: 'Missing hub scans',
  eta_delay: 'Delivery estimate delay',
  exception_lag: 'Delayed exception updates',
  unknown: 'Unclassified alert',
}
async function request<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(
    '/api/' + path,
    body
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }
      : {},
  )
  if (!res.ok)
    throw Error(
      (await res.json().catch(() => ({}))).detail ||
        'Request failed. Check the Relay service.',
    )
  return res.json()
}
function Badge({ value }: { value: string }) {
  return (
    <span className={'badge ' + value.toLowerCase().split(' ')[0]}>
      {value === 'PASS' ? (
        <Check />
      ) : value === 'Critical' ? (
        <TriangleAlert />
      ) : (
        <i />
      )}
      {human(value)}
    </span>
  )
}
function Flow({ r }: { r: Result }) {
  const edges = r.graph.edges.filter((e) => e.status === 'confirmed')
  const target = r.alert.component
  const active = r.proofs.find((p) => p.report.root_cause)?.report
    .dependency_path
  const up = edges.find((e) => e.target === target)?.source
  const from =
    edges.filter((e) => e.target === up).length === 1
      ? edges.find((e) => e.target === up)?.source
      : undefined
  const roots = [
    ...new Set(
      r.proofs
        .filter((p) => p.report.root_cause)
        .map((p) => p.report.dependency_path[0])
        .filter(Boolean),
    ),
  ]
  const nodes = active?.length
    ? active
    : [from, up, target].filter((n): n is string => !!n)
  const next = edges.filter((e) => e.source === target).map((e) => e.target)
  return (
    <section className="card flow">
      <div className="line">
        <h3>Data flow</h3>
        <small>
          <Route />
          Verified dependencies
        </small>
      </div>
      {!edges.length ? (
        <p>No verified path available.</p>
      ) : (
        <div className="rail">
          {nodes.map((n, i) => {
            const Icon =
              i === 0 ? Boxes : n === target ? PackageCheck : ScanLine
            return (
              <div className="stop" key={n}>
                <div
                  className={
                    'node ' +
                    (i === 0 && active ? 'origin' : n === target ? 'focus' : '')
                  }
                >
                  <Icon />
                  <div>
                    <strong>
                      {i === 0 && roots.length
                        ? roots.map((x) => labels[x] || human(x)).join(' + ')
                        : labels[n] || human(n)}
                    </strong>
                    <small>
                      {i === 0 && active
                        ? 'First affected'
                        : n === target
                          ? r.status === 'False alarm'
                            ? 'Within target'
                            : 'Alert source'
                          : 'Upstream'}
                    </small>
                  </div>
                </div>
                {(i < nodes.length - 1 || next.length > 0) && (
                  <span className="connector">
                    <ArrowRight />
                  </span>
                )}
              </div>
            )
          })}
          {next.length > 0 && (
            <div className="node next">
              <Layers />
              <div>
                <strong>
                  {next.map((n) => labels[n] || human(n)).join(' + ')}
                </strong>
                <small>Downstream exposure</small>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}
function RunView({
  r,
  config,
  review,
  busy,
}: {
  r: Result
  config: Setup
  review: (s: string) => void
  busy: boolean
}) {
  const [tab, setTab] = useState('Diagnosis'),
    [filter, setFilter] = useState(''),
    [eid, setId] = useState('')
  const jump = (id: string) => {
    setId(id)
    setFilter('')
    setTab('Evidence')
    requestAnimationFrame(() =>
      document
        .getElementById(id)
        ?.scrollIntoView({ block: 'center', behavior: 'smooth' }),
    )
  }
  const cite = (ids: string[]) =>
    ids.map((id) => (
      <button className="cite" key={id} onClick={() => jump(id)}>
        {id}
      </button>
    ))
  const reviews = r.reviews || []
  const healthy = r.status === 'False alarm'
  const unresolved = !r.root_causes.length && !healthy
  const delay = r.lag !== null && r.lag > r.alert.threshold_min
  const sales = r.alert.signal === 'data_lag'
  const stats = [
    {
      label: sales ? 'Refresh lag (at alert time)' : 'Tracking lag (at alert time)',
      value: r.lag == null ? 'Unknown' : r.lag + ' min',
      info: 'Target ≤ ' + r.alert.threshold_min + ' min',
      Icon: Clock3,
    },
    {
      label: 'Updates affected',
      value: fmt(r.affected_updates),
      info: sales ? 'Sales records' : 'Tracking records',
      Icon: Box,
    },
    {
      label: 'Investigation time',
      value:
        r.usage.elapsed_ms < 1000
          ? Math.round(r.usage.elapsed_ms) + ' ms'
          : (r.usage.elapsed_ms / 1000).toFixed(2) + ' s',
      info: r.usage.tool_calls + ' reads · ' + r.usage.rounds + ' rounds',
      Icon: Timer,
    },
    {
      label: 'Analysis mode',
      value: r.usage.mode,
      info:
        r.usage.model_calls +
        ' model calls · ' +
        fmt(r.usage.tokens) +
        ' tokens',
      Icon: Zap,
    },
  ]
  function download() {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(r, null, 2)], { type: 'application/json' }),
    )
    a.download = r.id + '.json'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 3000)
  }
  return (
    <>
      <div className="casehead">
        <div>
          <div className="line left">
            <span className="id">{r.id}</span>
            <Badge value={r.severity} />
            <span className="tag">{r.source}</span>
          </div>
          <h1>
            {healthy
              ? 'Tracking alert cleared'
              : titles[r.alert.signal] || 'Shipment operations'}
          </h1>
          <div className="location">
            <MapPin />
            {config.hubs[r.alert.site] || r.alert.site} hub · {r.alert.site}
            <span /> {r.created_at.slice(0, 10)} · {clock(r.created_at)}
          </div>
        </div>
        <button className="outline" onClick={download}>
          <Download />
          Export JSON
        </button>
      </div>
      <div className="stats">
        {stats.map(({ Icon, label, value, info }) => (
          <div key={label}>
            <small>
              <Icon />
              {label}
            </small>
            <b className={label === 'Tracking lag' && delay ? 'orange' : ''}>
              {value}
            </b>
            <p>{info}</p>
          </div>
        ))}
      </div>
      <div className="tabs">
        {['Diagnosis', 'Evidence', 'Timeline', 'Investigation log', 'Review'].map((x) => (
          <button
            key={x}
            className={tab === x ? 'active' : ''}
            onClick={() => {
              setId('')
              setTab(x)
            }}
          >
            {x}
            {x === 'Evidence' && <em>{r.evidence.length}</em>}
          </button>
        ))}
      </div>
      {r.warnings.map((w, i) => (
        <div className="notice" key={i}>
          {w}
        </div>
      ))}
      {tab === 'Investigation log' && (
        <Responses
          calls={r.usage.models}
          trace={r.trace}
          reviews={r.proofs
            .map((p) => p.report.verification)
            .filter((v) => v.method === 'fresh_context_adversarial_review')}
        />
      )}
      {tab === 'Timeline' && (
        <div className="layout">
          <section className="card chronology">
            <h2>Incident timeline</h2>
            <p>Event time in UTC · Select a reference to inspect the source.</p>
            {!r.timeline?.length && <p>Run a fresh investigation to reconstruct the event order.</p>}
            {r.timeline?.map(t => <article key={t.ids.join()}>
              <time>{new Date(t.at).toISOString().slice(11,23)}</time>
              <div><strong>{t.role} · {t.component}</strong>
                <p>{config.tools[t.tool] || t.tool}</p>
                <small>Captured {fmt(t.delay_ms)} ms later · ±{t.uncertainty_ms} ms</small>
                {!!t.overlaps.length && <p>Order unresolved with {t.overlaps.join(', ')}</p>}
              </div><div>{cite(t.ids)}</div>
            </article>)}
          </section>
          <div className="stack">
            <section className="card">
              <h3>Dependency paths</h3>
              {r.graph.edges.map((e,i)=><p key={i}><b>{e.source} → {e.target}</b><br/>
                {e.origin || 'registry'} · {e.status} {e.last_verified_at && clock(e.last_verified_at)}</p>)}
              {!r.graph.edges.length && <p>No verified lineage available.</p>}
            </section>
            <section className="card">
              <h3>Read audit</h3>
              {r.audit?.map((a,i)=><p key={i}>{a.source || r.source} · {config.tools[a.tool] || a.tool} · <b>{a.status}</b></p>)}
            </section>
          </div>
        </div>
      )}
      {tab === 'Diagnosis' && (
        <>
          <div className="layout">
            <div className="stack">
              <section className="card diagnosis">
                <div className="line">
                  <span className="kicker">
                    <Activity />
                    Investigation result · UTC
                  </span>
                  <Badge value={r.status} />
                </div>
                {healthy ? (
                  <>
                    <h2>Tracking is within the freshness target</h2>
                    <p>
                      Two monitors agree. Scans are completing and no stale
                      updates were observed.
                    </p>
                    {cite(
                      r.trace.find((x) => x.step === 'Validate freshness alert')
                        ?.evidence_ids || [],
                    )}
                  </>
                ) : (
                  <>
                    {unresolved && (
                      <>
                        <h2>Root cause still open</h2>
                        <p>
                          {r.unexplained.join(' ') ||
                            'Evidence is insufficient to confirm a cause.'}
                        </p>
                      </>
                    )}
                    {r.proofs.map((p) => (
                      <div className="cause" key={p.key}>
                        {p.report.root_cause ? (
                          <h2>{p.title}</h2>
                        ) : (
                          <p className="pending">
                            Unverified hypothesis · {p.title}
                          </p>
                        )}
                        <div className="line left">
                          <strong>{p.domain}</strong>
                          <small>
                            {p.report.confidence.status.split('/').at(-1)}{' '}
                            confidence
                          </small>
                        </div>
                        {r.evidence
                          .filter((e) => p.ordered_ids.includes(e.id))
                          .map((e) => (
                            <div key={e.id} className="fact">
                              {cite([e.id])}
                              <small>{clock(e.event_time).slice(0, 8)}</small>
                              <span>
                                {fact(e, r.source === 'Live simulation')}
                              </span>
                            </div>
                          ))}
                      </div>
                    ))}
                    {r.open_leads?.map(l => <p key={l.title}><b>{l.title}</b> {cite(l.ids)} · {l.status}<br/>{l.test}</p>)}
                    {r.proofs.map(({key,report}) => {
                      const replay = report.counterfactual
                      if (!replay) return null
                      return <details key={key} className="replay"><summary>Isolated check · {key} · {replay.status.toLowerCase()}</summary>
                        <p>{replay.method.replaceAll('_',' ')}</p>
                        {Object.entries(replay.result).map(([k,v])=><p key={k}>{k.replaceAll('_',' ')} · <b>{String(v)}</b></p>)}
                        <small>{replay.limitations.join(' ')}</small>
                      </details>
                    })}
                    <div className="impact">
                      <Box />
                      <div>
                        <strong>{sales ? "Reporting impact" : "Shipment impact"}</strong>
                        <p>
                          {sales ? 'Daily sales totals are stale. Source orders remain available for investigation.' : delay
                            ? 'Tracking information is stale. A physical delivery delay has not been established.'
                            : 'The physical delivery status is unknown.'}
                        </p>
                      </div>
                    </div>
                  </>
                )}
                {(r.missing.length > 0 || r.status === 'Partial') && (
                  <div className="notice">
                    <strong>Further investigation needed</strong>
                    <p>
                      {[
                        ...r.missing,
                        ...(r.status === 'Partial' ? r.unexplained : []),
                      ].join(' · ')}
                    </p>
                  </div>
                )}
              </section>
            </div>
            <section className="card checks">
              <h3>
                <ShieldCheck />
                Verification
              </h3>
              {r.proofs.length === 0 && (
                <p>
                  {healthy
                    ? 'No cause to verify. The alert was cleared during triage.'
                    : 'No mechanism met the minimum evidence requirements. Compare a healthy run and inspect additional upstream sources.'}
                </p>
              )}
              {r.proofs.map((p) => {
                const g = p.report.proof_gates
                return (
                  <div key={p.key}>
                    {r.proofs.length > 1 && <h4>{p.domain}</h4>}
                    {Object.entries({
                      'Source validity': g.source_validity,
                      'Time order': g.temporal_consistency,
                      'Causal link': g.causal_mechanism,
                      'Other explanations': g.rival_explanations,
                    }).map(([k, v]) => (
                      <div className="check line" key={k}>
                        <span>{k}</span>
                        <Badge value={v} />
                      </div>
                    ))}
                    {g.unresolved_questions
                      .filter((q) => !r.missing.includes(q))
                      .map((q) => (
                        <p key={q}>{q}</p>
                      ))}
                    <small>{human(p.report.verification.method)}</small>
                  </div>
                )
              })}
              <button className="textlink" onClick={() => setTab('Evidence')}>
                Inspect evidence <ArrowRight />
              </button>
            </section>
          </div>
          {(() => {
            const reviews = r.proofs
              .map((p) => p.report.verification)
              .filter((v) => v.method === 'fresh_context_adversarial_review')
            const flagCount = reviews.reduce(
              (sum, v) =>
                sum +
                (v.unsupported_claims?.length ?? 0) +
                (v.temporal_inconsistencies?.length ?? 0) +
                (v.contradicting_evidence_ids?.length ?? 0),
              0,
            )
            if (!r.usage.models.length && !flagCount) return null
            return (
              <details className="card" open={flagCount > 0 || undefined}>
                <summary>
                  Gemini responses ({r.usage.models.length})
                  {flagCount > 0 &&
                    ` · ${flagCount} ${flagCount === 1 ? 'review flag' : 'review flags'}`}
                </summary>
                <Responses
                  calls={r.usage.models}
                  trace={r.trace}
                  reviews={reviews}
                />
              </details>
            )
          })()}
          <Flow r={r} />
          {r.hypotheses.length > 0 && (
            <section className="card">
              <h3>Explanations considered</h3>
              {r.hypotheses.map((h) => (
                <details key={h.key}>
                  <summary>
                    {h.title}
                    <Badge
                      value={
                        r.proofs.find((p) => p.key === h.key)?.report.root_cause
                          ? 'Supported'
                          : h.state
                      }
                    />
                  </summary>
                  <p>Alternative · {h.rival}</p>
                  {Object.entries(h.checks).map(([n, v]) => (
                    <div className="line" key={n}>
                      {config.tools[n]}
                      <span>{v}</span>
                    </div>
                  ))}
                </details>
              ))}
            </section>
          )}
        </>
      )}
      {tab === 'Evidence' && (
        <section className="card">
          <div className="line">
            <h3>Retrieved observations</h3>
            <input
              placeholder="Filter evidence"
              aria-label="Filter evidence"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
          </div>
          <p>
            Ordered by event time. Expand a source to inspect its recorded
            values.
          </p>
          {r.evidence
            .filter((x) =>
              JSON.stringify(x).toLowerCase().includes(filter.toLowerCase()),
            )
            .map((x) => (
              <details id={x.id} key={x.id} open={eid === x.id || undefined}>
                <summary>
                  <span className="mono">{x.id}</span>
                  <strong>{x.label}</strong>
                  <small>{clock(x.event_time)}</small>
                  <ChevronDown />
                </summary>
                <p>
                  {x.component} · {x.source_ref} · {x.availability} ·{' '}
                  {x.freshness} · {x.coverage} coverage
                </p>
                <pre>{JSON.stringify(x.redacted_value, null, 2)}</pre>
              </details>
            ))}
          {!r.evidence.some((x) =>
            JSON.stringify(x).toLowerCase().includes(filter.toLowerCase()),
          ) && <p>No matching observations.</p>}
        </section>
      )}
      {tab === 'Investigation log' && (
        <>
          {!!r.execution?.length && (
            <>
              {r.execution.some((v) => v.checks?.length) && (
                <InvestigationMap
                  key={r.id}
                  visits={r.execution}
                  phase="Recorded"
                />
              )}
              <details className="card">
                <summary>
                  Technical trace · LangGraph <ChevronDown />
                </summary>
                <AgentFlow key={r.id} visits={r.execution} phase="Recorded" />
              </details>
            </>
          )}
          <section className="card">
            <h3>Investigation timeline</h3>
            {r.trace.map((x, i) => (
              <div key={i} className="event">
                <i>{i + 1}</i>
                <div>
                  <strong>{x.step}</strong>
                  <small> +{x.elapsed_ms} ms</small>
                  <p>{x.detail}</p>
                  {cite(x.evidence_ids)}
                </div>
              </div>
            ))}
          </section>
          <section className="card">
            <h3>Tool and model usage</h3>
            {r.tools.map((t) => (
              <div className="check line" key={t.tool}>
                <span>
                  {t.round} · {t.label}
                </span>
                <small>
                  {t.status} · {t.ms} ms
                </small>
              </div>
            ))}
            {r.usage.models.map((m) => (
              <p key={m.purpose}>
                {m.purpose} · {m.model} · {m.status}
              </p>
            ))}
          </section>
        </>
      )}
      {tab === 'Review' && (
        <section className="card">
          <h3>Review the diagnosis</h3>
          <p>
            This records feedback in Relay. No changes are applied to shipment
            systems.
          </p>
          <div className="actions">
            {['acknowledge', 'reopen', 'reject'].map((d) => (
              <button
                key={d}
                disabled={busy}
                className="outline"
                onClick={() => review(d)}
              >
                {d === 'acknowledge' ? <CircleCheck /> : null}
                {d === 'reopen'
                  ? 'Request more evidence'
                  : d === 'reject'
                    ? 'Reject diagnosis'
                    : 'Acknowledge'}
              </button>
            ))}
          </div>
          {reviews.map((v, i) => (
            <div className="check line" key={i}>
              <b>{v.decision}</b>
              {v.at.slice(0, 10)} · {clock(v.at)}
            </div>
          ))}
        </section>
      )}
    </>
  )
}

export default function Workspace() {
  const guide = useRef<HTMLDialogElement>(null)
  const [book, chooseBook] = useState<Book>()
  const example = book ? exampleFor(book) : ''
  const [preset, setPreset] = useState<{ fault: string }>()
  const [config, setConfig] = useState<Setup>(),
    [runs, setRuns] = useState<Summary[]>([]),
    [run, setRun] = useState<Result>()
  const [sim, setSim] = useState(initial),
    [page, setPage] = useState('Live flow'),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(''),
    [search, setSearch] = useState('')
  const dialog = useRef<HTMLDialogElement>(null),
    file = useRef<HTMLInputElement>(null)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    let alive = true
    ;(async () => {
      try {
        const [setup, items] = await Promise.all([
          request<Setup>('config'),
          request<Summary[]>('runs'),
        ])
        if (!alive) return
        setConfig(setup)
        setSim((prev) => ({ ...prev, gemini: setup.gemini }))
        setRuns(items)
        if (items.length) {
          const latest = await request<Result>('runs/' + items[0].id)
          if (alive) setRun(latest)
        }
      } catch {
        if (alive)
          setError(
            'Relay could not load the backend. Check that the API is running and reload.',
          )
      } finally {
        if (alive) setLoading(false)
      }
    })()
    return () => {
      alive = false
    }
  }, [])
  async function perform(
    work: () => Promise<Result>,
    message: string,
    review = false,
  ) {
    if (busy) return
    setBusy(message)
    setError('')
    try {
      const item = await work()
      setRun(item)
      if (!review) {
        setPage('Investigation')
        setRuns((old) =>
          old.find((x) => x.id === item.id)
            ? old
            : [item, ...old].slice(0, 100),
        )
        window.scrollTo(0, 0)
      }
      dialog.current?.close()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Request failed. Try again.')
    } finally {
      setBusy('')
    }
  }
  function open() {
    setError('')
    dialog.current?.showModal()
  }
  function visit(next: string) {
    if (next === 'Run history' || next === 'Investigation') {
      request<Summary[]>('runs')
        .then((items) => {
          setRuns(items)
          if (next === 'Investigation' && items[0] && items[0].id !== run?.id)
            request<Result>('runs/' + items[0].id)
              .then(setRun)
              .catch(() => setError('Could not load report'))
        })
        .catch(() => setError('Could not load history'))
    }
    setPage(next)
    setSearch('')
    setError('')
    window.scrollTo(0, 0)
  }
  const filtered = runs.filter((r) =>
    [
      r.id,
      r.alert.site,
      config?.hubs[r.alert.site],
      r.status,
      ...r.root_causes,
      ...r.failure_domains,
    ]
      .join(' ')
      .toLowerCase()
      .includes(search.toLowerCase()),
  )
  return (
    <>
      <header>
        <div className="bar">
          <div className="brand">
            <img src="/relay.svg" width="37" height="37" alt="" />
            Relay
          </div>
          <nav>
            {import.meta.env.VITE_RELAY_API === 'same-origin' && <button onClick={() => location.assign('/')}>Home</button>}
            {[
              ['Live flow', Radio],
              ['Investigation', Activity],
              ['Run history', History],
              ['Playbooks', BookOpen],
            ].map(([name, Icon]) => (
              <button
                key={String(name)}
                className={page === name ? 'active' : ''}
                onClick={() => visit(String(name))}
              >
                <Icon />
                {String(name)}
              </button>
            ))}
          </nav>
          <button
            className="primary"
            onClick={open}
            disabled={!config || !!busy}
          >
            <FlaskConical />
            Snapshot lab
          </button>
        </div>
      </header>
      <main>
        {error && (
          <div role="alert" className="notice">
            {error} <button onClick={() => location.reload()}>Reload</button>
          </div>
        )}
        {loading && <p role="status">Loading investigations… {import.meta.env.VITE_RELAY_API === 'same-origin' && 'The free server may take a minute to wake up.'}</p>}
        {busy && (
          <div className="busy" role="status">
            <Workflow />
            {busy}
          </div>
        )}
        {config && !loading && (
          <div hidden={page !== 'Live flow'}>
            <Live
              preset={preset}
              hubs={config.hubs}
              show={(id) =>
                perform(() => request('runs/' + id), 'Loading report…')
              }
            />
          </div>
        )}
        {config && page === 'Investigation' && run && (
          <RunView
            key={run.id}
            config={config}
            r={run}
            busy={!!busy}
            review={(d) =>
              perform(
                () => request('runs/' + run.id + '/review', { decision: d }),
                'Recording review…',
                true,
              )
            }
          />
        )}
        {config && page === 'Investigation' && !run && !loading && (
          <section className="card empty">
            <img src="/relay.svg" width="50" height="50" alt="" />
            <h1>Investigate a shipment alert</h1>
            <p>
              Simulate a delay in tracking data or open an observation bundle.
              Relay will check possible causes and show the evidence.
            </p>
            <button className="primary" onClick={open}>
              <Play />
              Start investigation
            </button>
          </section>
        )}
        {config && page === 'Run history' && (
          <>
            <div className="casehead">
              <div>
                <div className="kicker">
                  <History />
                  Recent investigations
                </div>
                <h1>Run history</h1>
                <p>Up to 100 investigations saved locally.</p>
              </div>
              <label className="search">
                <Search />
                <input
                  placeholder="Find a hub, cause or ID"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </label>
            </div>
            <section className="card list">
              {filtered.map((x) => (
                <button
                  className="history"
                  key={x.id}
                  disabled={!!busy}
                  onClick={() =>
                    perform(() => request('runs/' + x.id), 'Loading report…')
                  }
                >
                  <div>
                    <b>{x.alert.site}</b>
                    <small>{x.source}</small>
                  </div>
                  <div>
                    <strong>
                      {x.root_causes.join(' + ') || titles[x.alert.signal]}
                    </strong>
                    <small>
                      {x.id} · {x.created_at.slice(0, 10)} ·{' '}
                      {clock(x.created_at)}
                    </small>
                  </div>
                  <Badge value={x.status} />
                  <ChevronRight />
                </button>
              ))}
              {!filtered.length && <p>No matching investigations.</p>}
            </section>
          </>
        )}
        {config && page === 'Playbooks' && (
          <>
            <div className="casehead">
              <div>
                <div className="kicker">
                  <BookOpen />
                  Investigation library
                </div>
                <h1>Failure playbooks</h1>
                <p>
                  {config.books.length} investigation guides across{' '}
                  {new Set(config.books.map((b) => b.domain)).size} domains.
                  Select a guide to see what Relay checks and try a simulated
                  incident.
                </p>
              </div>
            </div>
            <div className="books">
              {config.books.map((b) => (
                <button
                  className="card guidecard"
                  key={b.title}
                  aria-haspopup="dialog"
                  onClick={() => {
                    chooseBook(b)
                    guide.current?.showModal()
                  }}
                >
                  <span className="kicker">
                    {b.domain} · {b.tools.length} checks
                  </span>
                  <strong>{b.title}</strong>
                  <span>{b.effect}</span>
                  <span className="textlink">
                    Explore playbook <ArrowRight />
                  </span>
                </button>
              ))}
            </div>
            <dialog ref={guide} className="guide" aria-labelledby="booktitle">
              {book && (
                <>
                  <div className="line">
                    <span className="kicker">
                      <BookOpen />
                      {book.domain} · Playbook
                    </span>
                    <button
                      aria-label="Close playbook"
                      onClick={() => guide.current?.close()}
                    >
                      <X />
                    </button>
                  </div>
                  <h2 id="booktitle">{book.title}</h2>
                  <p>Observed symptom · {book.effect}</p>
                  <h3>What would support this cause?</h3>
                  <p>{guides[example]}</p>
                  <h3>Evidence to check</h3>
                  <ul>
                    {book.tools.map((t) => (
                      <li key={t}>{config.tools[t]}</li>
                    ))}
                  </ul>
                  <p>
                    <b>Also consider</b> · {book.rival}
                  </p>
                  <p className="guidehint">
                    Missing evidence stays unknown. Gemini can suggest checks
                    and review findings. Relay evaluates the evidence locally.
                  </p>
                  <div className="actions">
                    {[
                      'quota',
                      'burst',
                      'outage',
                      'schema',
                      'auth',
                      'pipeline',
                    ].includes(example) && (
                      <button
                        className="primary"
                        onClick={() => {
                          guide.current?.close()
                          setPreset({ fault: example })
                          visit('Live flow')
                        }}
                      >
                        <Radio />
                        Set up live fault
                      </button>
                    )}
                    {config.scenarios[example] && (
                      <button
                        className="textlink"
                        onClick={() => {
                          guide.current?.close()
                          setSim({
                            ...initial,
                            scenario: example,
                            gemini: config.gemini,
                          })
                          open()
                        }}
                      >
                        <FlaskConical />
                        Try in Snapshot lab
                      </button>
                    )}
                  </div>
                </>
              )}
            </dialog>
          </>
        )}
        <footer>
          <span>
            <ShieldCheck />
            Read-only investigation
          </span>
          <span>
            <CloudOff />
            Local workspace · No live FedEx data
          </span>
        </footer>
      </main>
      <dialog
        ref={dialog}
        onCancel={(e) => {
          if (busy) e.preventDefault()
        }}
        aria-labelledby="simulate-title"
      >
        {config && (
          <form
            onSubmit={(e) => {
              e.preventDefault()
              perform(
                () => request('simulate', sim),
                'Investigating the alert…',
              )
            }}
          >
            <div className="line">
              <span className="kicker">
                <FlaskConical />
                Local simulator
              </span>
              <button
                type="button"
                aria-label="Close"
                disabled={!!busy}
                onClick={() => dialog.current?.close()}
              >
                <X />
              </button>
            </div>
            <h2 id="simulate-title">Simulate an incident</h2>
            <p>
              Only the telemetry generator sees the selected fault. The
              investigator gets an alert and read-only tools.
            </p>
            <button type="button" className="outline" disabled={!!busy}
              onClick={() => perform(() => request('analytics', {}), 'Checking the sales pipeline…')}>
              Run sales analytics demo
            </button>
            <label>
              Failure scenario
              <select
                value={sim.scenario}
                onChange={(e) =>
                  setSim({
                    ...sim,
                    scenario: e.target.value,
                    withhold: false,
                    volume: sim.volume || 1840,
                  })
                }
              >
                {Object.entries(config.scenarios).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v[0]} · {v[1]}
                  </option>
                ))}
              </select>
            </label>
            <p>{config.scenarios[sim.scenario][2]}</p>
            <div className="columns">
              <label>
                Shipment hub
                <select
                  value={sim.site}
                  onChange={(e) => setSim({ ...sim, site: e.target.value })}
                >
                  {Object.entries(config.hubs).map(([k, v]) => (
                    <option key={k} value={k}>
                      {k} · {v}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Updates affected
                <input
                  min={1}
                  max={100000}
                  type="number"
                  disabled={sim.scenario === 'healthy'}
                  value={sim.scenario === 'healthy' ? 0 : sim.volume || ''}
                  required
                  onChange={(e) =>
                    setSim({ ...sim, volume: Number(e.target.value) })
                  }
                />
              </label>
            </div>
            {['quota', 'burst', 'late', 'compound'].includes(sim.scenario) && (
              <label className="switch">
                <input
                  type="checkbox"
                  checked={sim.withhold}
                  onChange={(e) =>
                    setSim({ ...sim, withhold: e.target.checked })
                  }
                />
                Hide quota history from the investigator
              </label>
            )}
            <label className="switch">
              <input
                type="checkbox"
                disabled={!config.gemini}
                checked={sim.gemini}
                onChange={(e) => setSim({ ...sim, gemini: e.target.checked })}
              />
              {config.gemini
                ? 'Use Gemini for planning and review'
                : 'Gemini unavailable · Local analysis only'}
            </label>
            {error && (
              <div role="alert" className="notice">
                {error}
              </div>
            )}
            <button className="primary wide" disabled={!!busy}>
              {busy || 'Run investigation'}
              <ArrowRight />
            </button>
            <input
              ref={file}
              type="file"
              hidden
              accept="application/json,.json"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (!f) return
                e.target.value = ''
                perform(async () => {
                  if (f.size > 256000)
                    throw Error('Select a JSON file under 256 KB.')
                  return request('investigate', JSON.parse(await f.text()))
                }, 'Checking snapshot…')
              }}
            />
            <button
              type="button"
              className="textlink wide"
              onClick={() => file.current?.click()}
              disabled={!!busy}
            >
              <Upload />
              Analyze a JSON snapshot offline
            </button>
          </form>
        )}
      </dialog>
    </>
  )
}
