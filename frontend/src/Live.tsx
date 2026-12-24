import { nowChecking } from './investigationStatus'
import InvestigationMap, { type Read } from './InvestigationMap'
import { Responses, type Visit, type Review } from './AgentFlow'
import { useState, useEffect, useRef } from 'react'
import {
  Boxes,
  ScanLine,
  Radio,
  ArrowRight,
  Bell,
  Truck,
  TriangleAlert,
  Activity,
  RotateCcw,
  Play,
  Sparkles,
  Server,
  Maximize2,
  Minimize2,
  Database,
  FileCheck2,
  KeyRound,
  Route,
  Clock3,
  ShieldCheck,
} from 'lucide-react'
import './live.css'
type Line = {
  execution?: Visit[]
  reviews?: Review[]
  requested_model?: boolean
  phase: string
  tick: number
  site: string
  load: number
  published: number
  lag: number
  pending: number
  errors: string
  trend: number[][]
  events: { step: string; detail: string; kind: string; at: string }[]
  fault: string | null
  choices: Record<string, string>
  configured: boolean
  model: string
  seconds: number | null
  id: string | null
  causes: string[]
  origins: string[]
  usage: { mode: string; model_calls: number; tokens: number | null } | null
}
function validLine(value: Line) {
  return value && Array.isArray(value.trend) &&
    value.trend.every(row => Array.isArray(row) && row.length >= 2 && row.every(Number.isFinite)) &&
    Array.isArray(value.events) && Array.isArray(value.causes) && Array.isArray(value.origins) &&
    typeof value.choices === 'object' && value.choices !== null && Number.isFinite(value.pending)
}
function formatDetail(text: string): string {
  const trimmed = text.trim()
  if (!trimmed.startsWith('{') || !trimmed.endsWith('}')) return text
  // Match strictly complete flat key: primitive pairs only (never drop values on truncation/nesting).
  const body = trimmed.slice(1, -1).trim()
  if (!body || body.includes('{') || body.includes('[')) return text
  const re =
    /^\s*['"]([^'"]+)['"]\s*:\s*('(?:[^'\\]*)'|"(?:[^"\\]*)"|-?\d+(?:\.\d+)?|True|False|None)\s*(?:,|$)/
  const pairs: string[] = []
  let rest = body
  while (rest.length > 0) {
    const m = re.exec(rest)
    if (!m) return text
    const rawKey = m[1].replaceAll('_', ' ')
    const label = rawKey.charAt(0).toUpperCase() + rawKey.slice(1)
    const val = m[2].replace(/^['"]|['"]$/g, '')
    pairs.push(`${label} ${val}`)
    rest = rest.slice(m[0].length).trim()
  }
  return pairs.length ? pairs.join(' · ') : text
}
type Props = {
  preset?: { fault: string }
  hubs: Record<string, string>
  show: (id: string) => void
}
type Tone = 'ok' | 'origin' | 'error' | 'suspect' | 'risk' | 'idle'
type NodeInfo = {
  id: string
  name: string
  icon: typeof Server
  x: number
  y: number
  value: string
  info: string
  tone: Tone
  tools: string[]
}
function Flow({
  s,
  down,
  linked,
  clear,
}: {
  s: Line
  down: boolean
  linked?: Read
  clear: () => void
}) {
  const last = s.execution?.at(-1)
  const working = last?.status === 'running'
  const reviewing = working ? (last.review_tools ?? []) : []
  const checking = working ? (last.checks ?? []) : []
  const currentTools = linked
    ? [linked.tool]
    : [...reviewing, ...checking.map((c) => c.tool)]

  const [selected, select] = useState(''),
    [large, expand] = useState(false)
  const panel = useRef<HTMLElement>(null)
  useEffect(() => {
    if (!large) return
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') expand(false)
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [large])
  const alert = s.lag > 5,
    failed = !!s.errors && !!s.fault,
    roots = failed ? s.origins : []
  const nodes: NodeInfo[] = []
  const add = (
    id: string,
    name: string,
    icon: typeof Server,
    x: number,
    y: number,
    value: string,
    info: string,
    tools: string[],
    tone: Tone = 'ok',
  ) => {
    const confirmed = roots.includes(id)
    nodes.push({
      id,
      name,
      icon,
      x,
      y,
      tools,
      value: confirmed ? 'Root cause' : value,
      info: confirmed
        ? (s.causes[roots.indexOf(id)] || name) + '. ' + info
        : info,
      tone: confirmed ? 'origin' : tone,
    })
  }
  const candidate = (pattern: RegExp): Tone =>
    failed && pattern.test(s.errors) && !roots.length ? 'suspect' : 'idle'
  const api = candidate(/429|503/),
    auth = candidate(/401/),
    schema = candidate(/malformed/),
    schedule = candidate(/Import/)
  const info = (state: Tone) => (state === 'suspect' ? 'Inspect' : 'Dependency')
  add(
    'hub',
    'Hub scans',
    Boxes,
    81,
    180,
    s.load + ' / sec',
    'Pickup, transit, out-for-delivery and delivery scans enter the local queue.',
    [],
  )
  add(
    'queue',
    'Scan queue',
    Database,
    265,
    180,
    s.pending.toLocaleString() + ' pending',
    'Unpublished SQLite records stay queued for retry. The oldest is ' +
      s.lag +
      ' simulated minutes old.',
    ['compare_runs'],
    s.pending ? 'risk' : 'ok',
  )
  add(
    'scan-ingest',
    'Ingestion',
    ScanLine,
    449,
    180,
    s.published + ' / sec',
    s.errors || 'The worker validates and publishes scan events.',
    ['get_recent_errors', 'get_api_responses', 'get_infrastructure'],
    failed ? 'error' : 'ok',
  )
  add(
    'tracking-view',
    'Tracking',
    Truck,
    633,
    180,
    s.lag + ' min lag',
    alert
      ? 'Tracking is stale. A physical delivery delay is unconfirmed.'
      : 'Relay watches tracking freshness against a five-minute target.',
    ['get_metrics'],
    alert ? 'risk' : 'ok',
  )
  add(
    'monitor',
    'Lag monitor',
    Activity,
    633,
    53,
    alert ? 'Alert fired' : 'Watching',
    'A breach starts a read-only investigation of the incident snapshot.',
    ['compare_runs', 'get_metrics'],
    alert ? 'risk' : 'ok',
  )
  add(
    'import-scheduler',
    'Scheduler',
    Clock3,
    265,
    53,
    info(schedule),
    'Controls when the worker starts processing queued scans. Check missed starts and queued jobs.',
    ['get_pipeline_history'],
    schedule,
  )
  add(
    'publisher-identity',
    'Credentials',
    KeyRound,
    81,
    307,
    info(auth),
    'Check the publisher identity if requests are rejected with HTTP 401.',
    ['get_access_audit'],
    auth,
  )
  add(
    'scan-feed',
    'Scan API',
    Server,
    265,
    307,
    info(api),
    'Compare request rate, quota changes, response codes and peer health before assigning blame.',
    [
      'get_quota_history',
      'get_api_metrics',
      'get_provider_health',
      'get_retry_history',
      'get_peer_consumer_health',
    ],
    api,
  )
  add(
    'scan-contract',
    'Scan schema',
    FileCheck2,
    449,
    307,
    info(schema),
    'The scan code is mandatory. A missing field prevents publication.',
    ['get_schema_diff', 'get_quality_checks'],
    schema,
  )
  add(
    'eta',
    'ETA updates',
    Route,
    817,
    110,
    alert ? 'At risk' : 'Modeled',
    'Estimated delivery updates depend on tracking freshness. This downstream consumer is modeled only.',
    [],
    alert ? 'risk' : 'idle',
  )
  add(
    'alerts',
    'Notifications',
    Bell,
    817,
    250,
    alert ? 'At risk' : 'Modeled',
    'Late tracking data can delay customer messages. No notifications are sent.',
    [],
    alert ? 'risk' : 'idle',
  )
  const edges: [string, string, string][] = [
    ['hub', 'queue', 'M151 180H191'],
    ['queue', 'scan-ingest', 'M335 180H375'],
    ['scan-ingest', 'tracking-view', 'M519 180H559'],
    ['import-scheduler', 'queue', 'M265 86V143'],
    ['publisher-identity', 'scan-feed', 'M151 307H191'],
    ['scan-feed', 'scan-ingest', 'M309 275C309 225 419 269 419 217'],
    ['scan-contract', 'scan-ingest', 'M467 274V217'],
    ['tracking-view', 'monitor', 'M633 147V90'],
    ['tracking-view', 'eta', 'M703 170C732 170 712 110 743 110'],
    ['tracking-view', 'alerts', 'M703 190C732 190 712 250 743 250'],
  ]
  const byId = (id: string) => nodes.find((n) => n.id === id)!
  const highlighted = nodes.filter(
    (n) =>
      currentTools.some((t) => n.tools.includes(t)) ||
      n.id === linked?.component ||
      (currentTools.includes('get_dependencies') && n.tools.length > 0),
  )
  const focus =
    byId(selected) ||
    (linked?.component && byId(linked.component)) ||
    highlighted[0] ||
    nodes.find((n) => n.tone === 'origin') ||
    nodes.find((n) => n.tone === 'suspect') ||
    byId(s.pending ? 'queue' : 'tracking-view')
  const reads = s.events.filter((e) =>
    focus.tools.includes(e.step.replace(/^Read /, '')),
  )
  const headline = down
    ? 'Telemetry paused'
    : roots.length
      ? 'Origin confirmed · ' +
        roots.map((id) => byId(id)?.name || id).join(' + ')
      : failed
        ? s.phase === 'Inconclusive'
          ? 'Cause unresolved · inspect highlighted services'
          : 'Ingestion error · investigating upstream'
        : s.pending
          ? 'Recovery in progress'
          : 'Shipment data flow'
  return (
    <section
      className={
        'mapbox network ' + (large ? 'big ' : '') + (down ? 'stale' : '')
      }
      ref={panel}
    >
      <div className="line">
        <strong aria-live="polite">
          <Radio />
          {linked
            ? 'Evidence · ' + linked.label
            : working
              ? nowChecking(s.execution ?? [], s.phase)
              : headline}
        </strong>
        <button
          onClick={() => expand(!large)}
          aria-label={large ? 'Collapse graph' : 'Expand graph'}
        >
          {large ? <Minimize2 /> : <Maximize2 />}
          {large ? 'Collapse' : 'Expand'}
        </button>
      </div>
      <div className="networkScroll">
        <svg
          className="topology"
          viewBox="0 0 898 360"
          role="group"
          aria-label="Live shipment pipeline. Select a node for details."
        >
          <defs>
            <marker
              id="pointer"
              viewBox="0 0 8 8"
              markerWidth="5"
              markerHeight="5"
              refX="7"
              refY="4"
              orient="auto-start-reverse"
            >
              <path d="M0 0L8 4L0 8Z" fill="context-stroke" />
            </marker>
          </defs>
          {edges.map(([a, b, d]) => {
            const color =
              byId(a).tone === 'origin' ||
              (roots.includes('publisher-identity') && a === 'scan-feed') ||
              (roots.includes('import-scheduler') && a === 'queue')
                ? 'origin'
                : byId(a).tone === 'suspect'
                  ? 'suspect'
                  : byId(a).tone === 'error' || byId(b).tone === 'risk'
                    ? 'risk'
                    : byId(a).tone === 'idle' || byId(b).tone === 'idle'
                      ? 'idle'
                      : 'ok'
            return (
              <g className={'wire ' + color} key={a + b}>
                <path d={d} markerEnd="url(#pointer)" />
                <path className="travel" d={d} />
              </g>
            )
          })}
          {nodes.map(({ id, name, x, y, icon: Icon, tone, value }) => (
            <g
              key={id}
              className={
                'vertex ' +
                tone +
                (focus.id === id ? ' focused' : '') +
                (highlighted.some((n) => n.id === id) ? ' checking' : '')
              }
              role="button"
              tabIndex={0}
              aria-label={name + ' · ' + value}
              aria-pressed={focus.id === id}
              transform={'translate(' + x + ' ' + y + ')'}
              onKeyDown={(e) => {
                if (['Enter', ' '].includes(e.key)) {
                  e.preventDefault()
                  select(id)
                }
              }}
              onClick={() => select(selected === id ? '' : id)}
            >
              <rect x="-70" y="-32" width="140" height="64" rx="12" />
              <Icon x={-59} y={-10} width={20} height={20} />
              <text x="-31" y="-5">
                {name}
              </text>
              <text x="-31" y="16">
                {value}
              </text>
              {(tone === 'origin' ||
                tone === 'error' ||
                tone === 'suspect') && <circle cx="61" cy="-25" r="5" />}
            </g>
          ))}
        </svg>
      </div>
      <div className="legend graphkey">
        <span>Normal</span>
        <span>Inspect</span>
        <span>Observed error</span>
        <span>Confirmed origin</span>
        <span>At risk</span>
        <span>Dependency</span>
      </div>
      <div className="mapnote">
        <b>{focus.name}</b>
        {linked && (
          <span>
            {' '}
            {linked.component || linked.tool} ·{' '}
            {linked.evidence_id || linked.status} ·{' '}
          </span>
        )}
        {focus.info}
        {linked && <button onClick={clear}>Clear highlight</button>}
        {selected && <button onClick={() => select('')}>Auto focus</button>}
        {s.fault &&
          reads.map((e) => (
            <div key={e.step} className="readout">
              {e.step.slice(5).replaceAll('_', ' ')} · {formatDetail(e.detail)}
            </div>
          ))}
      </div>
      <div className="mapcaption">
        Select a service to inspect it · 1 second = 2 simulated minutes
      </div>
    </section>
  )
}
export default function Live({ hubs, show, preset }: Props) {
  const [s, set] = useState<Line>(),
    [fault, choice] = useState('quota'),
    [linked, link] = useState<Read>(),
    [agent, switchFlow] = useState(false),
    [site, hub] = useState('MEM'),
    [preference, mode] = useState<boolean>(),
    [hide, withhold] = useState(false),
    [failure, warn] = useState(''),
    [down, offline] = useState(false),
    [busy, wait] = useState(false)
  useEffect(() => {
    if (preset) {
      const reset = window.requestAnimationFrame(() => {
        choice(preset.fault)
        withhold(false)
      })
      document
        .querySelector('[aria-label="Introduce a failure"]')
        ?.scrollIntoView({ block: 'center' })
      return () => window.cancelAnimationFrame(reset)
    }
  }, [preset])
  const gem = !!s?.configured && (preference ?? true)
  const rev = useRef(0)
  useEffect(() => {
    let mounted = true,
      timer = 0,
      interval = 800
    async function poll() {
      const v = rev.current
      try {
        const response = await fetch('/api/line', {
          cache: 'no-store',
          signal: AbortSignal.timeout(3500),
        })
        if (!response.ok) throw Error()
        const line = await response.json()
        if (!validLine(line)) throw Error()
        if (mounted && v === rev.current) {
          if (!line.execution?.length) link(undefined)
          interval = line.phase === 'Investigating' ? 200 : 800
          set(line)
          offline(false)
        }
      } catch {
        if (mounted) offline(true)
      }
      if (mounted) timer = window.setTimeout(poll, interval)
    }
    poll()
    return () => {
      mounted = false
      clearTimeout(timer)
    }
  }, [])
  async function action(restore = false) {
    wait(true)
    warn('')
    rev.current++
    try {
      const headers: Record<string, string> = {
        'Content-Type': 'application/json',
      }
      const res = await fetch('/api/line/' + (restore ? 'restore' : 'inject'), {
        method: 'POST',
        headers,
        body: JSON.stringify(restore ? {} : { site, fault, hide, gemini: gem }),
      })
      const data = await res.json()
      if (!res.ok) throw Error(data.detail)
      rev.current++
      link(undefined)
      if (!validLine(data)) throw Error("Incomplete live state")
      set(data)
      offline(false)
    } catch (e) {
      warn(e instanceof Error ? e.message : 'Could not reach simulator.')
    } finally {
      wait(false)
    }
  }
  if (!s)
    return (
      <p role="status">
        {down
          ? 'Simulator unavailable. Reconnecting…'
          : 'Connecting to the scan line…'}
      </p>
    )
  const locked = s.phase !== 'Healthy',
    running = s.phase === 'Investigating'
  const max = Math.max(24, ...s.trend.flat())
  const points = (col: number) =>
    s.trend
      .map((row, i) =>
        [(40 - s.trend.length + i) * 5, 35 - (32 * row[col]) / max].join(','),
      )
      .join(' ')
  return (
    <div className="live">
      <div className="line liveheading">
        <div>
          <span className="kicker">
            <Radio />
            Live simulator · {locked ? s.site : site}
          </span>
          <h1>Shipment control room</h1>
        </div>
        <span className={'phase ' + (down ? 'bad' : locked ? 'alert' : '')}>
          <i />
          {down ? 'Disconnected' : s.phase}
        </span>
      </div>
      {(down || failure) && (
        <div className="notice" role="alert">
          {down ? 'Updates paused. Reconnecting to the local server.' : failure}
        </div>
      )}
      <div className="flowtoggle" role="group" aria-label="Graph view">
        <button
          aria-pressed={!agent}
          onClick={() => {
            link(undefined)
            switchFlow(false)
          }}
        >
          <Route />
          Production flow
        </button>
        <button aria-pressed={agent} onClick={() => switchFlow(true)}>
          <Activity />
          Investigation map
        </button>
      </div>
      <div className="livegrid">
        <div>
          {agent ? (
            <InvestigationMap
              key={s.execution?.length ? 'trace' : 'new'}
              visits={s.execution ?? []}
              phase={s.phase}
              locate={(c) => {
                link(c)
                switchFlow(false)
              }}
            />
          ) : (
            <Flow
              s={s}
              down={down}
              linked={linked}
              clear={() => link(undefined)}
            />
          )}
          <div className="strip">
            <div>
              <small>Pending scans</small>
              <b>{s.pending.toLocaleString()}</b>
            </div>
            <div>
              <small>Tracking lag</small>
              <b>{s.lag} min</b>
            </div>
            <div className="plot">
              <small>Incoming / published</small>
              <svg
                viewBox="0 0 200 38"
                preserveAspectRatio="none"
                aria-label="Incoming and published events"
              >
                <polyline
                  points={points(0)}
                  fill="none"
                  stroke="#e28227"
                  strokeWidth="2.5"
                />
                <polyline
                  points={points(1)}
                  fill="none"
                  stroke="#6331b5"
                  strokeWidth="2"
                />
              </svg>
            </div>
          </div>
        </div>
        <section className="card controls">
          <h3>
            <TriangleAlert />
            Fault controls
          </h3>
          {locked ? (
            <>
              <h2>{s.fault ? s.choices[s.fault] : 'Draining the queue'}</h2>
              <p>{s.errors || 'Watching incoming scans…'}</p>
              <p>
                {s.phase === 'Monitoring'
                  ? 'Relay starts when lag exceeds 5 simulated minutes.'
                  : running
                    ? 'Collecting evidence and checking explanations.'
                    : s.phase === 'Recovering'
                      ? 'Updates are being retried.'
                      : 'The report captures conditions when the alert fired.'}
              </p>
              <button
                className="outline wide"
                disabled={busy || running || down || !s.fault}
                onClick={() => action(true)}
              >
                <RotateCcw />
                Restore service
              </button>
              {s.fault && (
                <small>Auto-restore in {s.seconds}s · Simulator only</small>
              )}
            </>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                action()
              }}
            >
              <label>
                Shipment hub
                <select value={site} onChange={(e) => hub(e.target.value)}>
                  {Object.entries(hubs).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v} · {k}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Introduce a failure
                <select
                  aria-label="Introduce a failure"
                  value={fault}
                  onChange={(e) => {
                    choice(e.target.value)
                    withhold(false)
                  }}
                >
                  {Object.entries(s.choices).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              {['quota', 'burst', 'compound'].includes(fault) && (
                <label className="switch">
                  <input
                    type="checkbox"
                    checked={hide}
                    onChange={(e) => withhold(e.target.checked)}
                  />
                  Withhold quota history
                </label>
              )}
              <div className="modes">
                <button
                  type="button"
                  aria-pressed={!gem}
                  onClick={() => mode(false)}
                >
                  <Server />
                  Local
                </button>
                <button
                  type="button"
                  disabled={!s.configured}
                  aria-pressed={gem}
                  onClick={() => mode(true)}
                >
                  <Sparkles />
                  Gemini
                </button>
              </div>
              <small>
                {gem
                  ? `${s.model} · Two stages using simulated data. One retry per stage for temporary errors (4 requests max).`
                  : s.configured
                    ? 'Local analysis · No Gemini calls'
                    : 'Local only · Set GOOGLE_API_KEY in the repository .env to enable Gemini.'}
              </small>
              <button className="primary wide" disabled={busy || down}>
                <Play />
                Simulate & investigate
              </button>
            </form>
          )}
        </section>
      </div>
      {(locked || running) && (
        <Responses
          calls={(s.execution ?? []).flatMap((v) => v.models ?? [])}
          requested={
            s.requested_model && (running || !!s.id || s.phase === 'Interrupted')
          }
          pending={running}
          reviews={s.reviews}
        />
      )}
      {s.id && (
        <button className="resultline" onClick={() => show(s.id!)}>
          <ShieldCheck />
          <div>
            <small>
              Last investigation · {s.usage?.mode} · {s.usage?.model_calls}{' '}
              model calls
            </small>
            <b>
              {s.causes.join(' + ') ||
                'Root cause unresolved · Review the evidence'}
            </b>
          </div>
          <span>
            View report <ArrowRight />
          </span>
        </button>
      )}
      <section className="card activity">
        <div className="line">
          <h3>
            <Activity />
            Live investigation
          </h3>
          <small>
            <Clock3 />
            Newest first · UTC
          </small>
        </div>
        {!s.events.length && (
          <p>
            Simulate a fault to see alerts, evidence reads, model activity and
            verification here.
          </p>
        )}
        {s.events.map((e, i) => (
          <div className={'logrow ' + e.kind} key={s.events.length - i}>
            <time>{e.at}</time>
            <div>
              <strong>{e.step}</strong>
              <p>{formatDetail(e.detail)}</p>
            </div>
          </div>
        ))}
      </section>
    </div>
  )
}
