import { nowChecking } from './investigationStatus'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Activity, ArrowRight, RotateCcw, X } from 'lucide-react'
import type { Visit } from './AgentFlow'
import './investigation.css'

export type Read = {
  tool: string
  label: string
  component?: string
  round: number
  status: string
  ms?: number
  reason?: string
  source?: string
  event_time?: string
  evidence_id?: string
  values?: Record<string, unknown>
  targets: string[]
  suggested: boolean
  rationale?: string
}
type Branch = {
  key: string
  title: string
  domain: string
  signal: string
  effect: string
  proposed: boolean
  state: string
  rival: string
  votes: Record<string, string>
}
type EventRow = {
  ids: string[]
  at: string
  delay_ms: number
  uncertainty_ms: number
  role: string
  overlaps: string[]
  component: string
}
type Edge = {
  source: string
  target: string
  origin?: string
  status: string
  last_verified_at?: string
}
type Audit = {
  tool: string
  status: string
  normalized_status?: string
  source?: string
  operation: string
}
type Test = {
  key: string
  path: string[]
  issues: string[]
  isolated?: {
    method: string
    status: string
    result: Record<string, unknown>
    limitations: string[]
  }
}
const utc = (date: string) => new Date(date).toISOString().slice(11, 23)
function PathInfo({ edge: e }: { edge: Edge }) {
  return (
    <p>
      {e.source} → {e.target} · {e.origin ?? 'registry'} · {e.status}
      {e.last_verified_at ? ' · ' + utc(e.last_verified_at) + ' UTC' : ''}
    </p>
  )
}
export type EvidenceFrame = {
  component?: string
  leads?: { title: string; ids: string[]; test: string; status: string }[]
  review?: {
    timeline: EventRow[]
    edges: Edge[]
    audit: Audit[]
    severity?: string
    connector: string
    hashes: Record<string, string>
    tests: Test[]
  }
  checks?: Read[]
  branches?: Branch[]
  signals?: string[]
  reviewing?: string
  review_tools?: string[]
  verdict?: string
  causes?: string[]
  missing?: string[]
}
const words = (s: string) => s.replaceAll('_', ' ')
const votes: Record<string, string> = {
  SUPPORTS: 'Supports',
  CONTRADICTS: 'Against',
  UNKNOWN: 'Unknown',
}
const colors: Record<string, string> = {
  SUPPORTS: '#6ee7c7',
  CONTRADICTS: '#ffad8e',
  UNKNOWN: '#d7ccef',
}
// Connector help only. The recorded run supplies all nodes, edges and results.
const purpose: Record<string, string> = {
  get_quota_history:
    'Did the provider lower its limit, or did requests exceed an unchanged limit?',
  get_api_metrics:
    'Compare request volume with its baseline. Throttling at normal demand points away from a traffic surge.',
  get_api_responses:
    'Distinguish rate limits (429), rejected credentials (401) and unavailable providers (503).',
  get_retry_history:
    'Check whether retries multiplied traffic enough to explain throttling.',
  get_peer_consumer_health:
    'Check whether other consumers failed too. Shared failures point upstream.',
  get_provider_health:
    'Compare independent provider probes with errors seen by the scan publisher.',
  get_access_audit:
    'Check whether denied requests coincide with expired credentials.',
  get_schema_diff:
    'Compare the scan format with the previous contract for removed mandatory fields.',
  get_quality_checks:
    'Check for missing IDs and duplicates to separate individual bad records from a format change.',
  get_pipeline_history:
    'Check whether jobs missed their scheduled start or ran and fell behind.',
  get_infrastructure:
    'Compare the available workers before and after the backlog began.',
  get_cloud_health:
    'Check whether failures span multiple zones in the same region.',
  get_query_history:
    'Check for arithmetic failures in the transformation that processes updates.',
  get_recent_changes:
    'Find deployments that could explain when the failures started.',
  get_code_health: 'Check whether exceptions are isolated to the new release.',
  get_metrics:
    'Measure how far tracking has fallen behind and how many updates are affected.',
  compare_runs:
    'Check the delay against a second monitor before treating it as an incident.',
  get_dependencies: 'Trace the upstream services that can affect tracking.',
  get_recent_errors:
    'Find which error signals are present and which explanations they rule out.',
}
function reading(c: Read) {
  if (c.status !== 'ok') return words(c.status)
  const v = c.values ?? {}
  const before = Object.keys(v).find(
    (k) =>
      k.startsWith('previous_') ||
      k.startsWith('baseline_') ||
      k.endsWith('_before'),
  )
  if (before) {
    const after = before
      .replace('previous_', 'current_')
      .replace('baseline_', '')
      .replace('_before', '_after')
    if (after in v)
      return (
        String(v[before]) +
        ' → ' +
        String(v[after]) +
        (v[before] === v[after] ? ' · unchanged' : '')
      )
  }
  if (Array.isArray(v.samples))
    return v.samples.map((x) => 'HTTP ' + x.status_code).join(' · ')
  if (c.tool === 'get_recent_errors')
    return (
      Object.entries(v)
        .filter(([, n]) => typeof n === 'number' && n > 0)
        .map(([k, n]) => words(k) + ' · ' + n)
        .join(', ') || 'No errors recorded'
    )
  const entries = Object.entries(v).filter(([, x]) => typeof x === 'number')
  const field = entries.find(([, x]) => !!x) ?? entries[0]
  return field ? words(field[0]) + ' · ' + field[1] : 'Read complete'
}
function rows(data: Record<string, unknown>, prefix = ''): string[][] {
  return Object.entries(data).flatMap(([k, v]): string[][] => {
    const name = prefix + words(k)
    if (Array.isArray(v))
      return [
        [
          name,
          v
            .map((entry) =>
              entry.source
                ? entry.source + ' → ' + entry.target
                : (entry.status_code ?? JSON.stringify(entry)),
            )
            .join(', '),
        ],
      ]
    if (v && typeof v === 'object')
      return rows(v as Record<string, unknown>, name + ' · ')
    return [[name, String(v)]]
  })
}

type Props = { visits: Visit[]; phase: string; locate?: (check: Read) => void }
export default function InvestigationMap({ visits, phase, locate }: Props) {
  const [cursor, seek] = useState<number | null>(null)
  const [chosen, choose] = useState('')
  const [tool, select] = useState('')
  const panel = useRef<HTMLDialogElement>(null)
  const grid = useRef<HTMLDivElement>(null)
  const [links, draw] = useState<
    { from: string; to: string; path: string; vote: string }[]
  >([])
  const replay = cursor !== null
  useEffect(() => {
    if (cursor === null || tool) return
    const t = setTimeout(
      () => seek(cursor + 1 >= visits.length ? null : cursor + 1),
      1200,
    )
    return () => clearTimeout(t)
  }, [cursor, visits.length, tool])
  const frames = visits.slice(0, cursor === null ? visits.length : cursor + 1)
  const last = frames.at(-1)
  const all = frames.flatMap((v) => v.checks ?? [])
  const signals = frames.find((v) => v.signals)?.signals ?? []
  const review = last?.review
  const sales = last?.component === 'sales-dashboard'
  const leads = frames.filter((v) => v.leads).at(-1)?.leads ?? []
  const branches: Branch[] = [
    ...(frames.filter((v) => v.branches).at(-1)?.branches ?? []),
    ...leads.map((l, i) => ({
      key: 'lead-' + i,
      title: l.title,
      domain: 'Open lead',
      signal: '',
      effect: l.test,
      proposed: false,
      state: 'lead',
      rival: '',
      votes: Object.fromEntries(
        all
          .filter((c) => c.evidence_id && l.ids.includes(c.evidence_id))
          .map((c) => [c.tool, l.status in votes ? l.status : 'UNKNOWN']),
      ),
    })),
  ]
  const tests = review?.tests.filter((t) => !chosen || t.key === chosen) ?? []
  const describe = (text: string) =>
    sales
      ? text
          .replaceAll(/scan(s)?\b/gi, (_, n) => (n ? 'records' : 'record'))
          .replaceAll(/tracking/gi, 'reporting')
          .replaceAll(/shipment/gi, 'sales')
      : text

  const linkedBase = (c: Read) =>
    c.round === 1 && branches.some((b) => b.votes[c.tool])
  const base = all.filter((c) => c.round === 1 && !linkedBase(c))
  const followUp = all.filter((c) => c.round > 1)
  const checks = [...followUp, ...all.filter(linkedBase)]
  const metrics = all.find((c) => c.tool === 'get_metrics')?.values
  const active = branches.find((b) => b.key === chosen)
  const check = all.find((c) => c.tool === tool)
  const event = review?.timeline.find(
    (e) => check?.evidence_id && e.ids.includes(check.evidence_id),
  )
  const audit = review?.audit.find((a) => a.tool === tool)
  const edges =
    review?.edges.filter(
      (e) =>
        tool === 'get_dependencies' ||
        e.source === check?.component ||
        e.target === check?.component,
    ) ?? []
  const next = check ? all.filter((c) => c.round === check.round + 1) : []
  const layout = JSON.stringify([
    branches,
    checks.map((c) => [c.tool, c.status]),
  ])
  useLayoutEffect(() => {
    const el = grid.current
    if (!el) {
      draw([])
      return
    }
    const [displayed]: [Branch[]] = JSON.parse(layout)
    const update = () => {
      const rect = el.getBoundingClientRect()
      const nodes = Array.from(el.querySelectorAll<HTMLElement>('[data-read]'))
      const result = Array.from(
        el.querySelectorAll<HTMLElement>('[data-branch]'),
      ).flatMap((node) => {
        const a = node.getBoundingClientRect()
        const b = displayed.find((x) => x.key === node.dataset.branch)!
        return nodes.flatMap((n) => {
          const id = n.dataset.read!
          const vote = b.votes[id]
          if (!vote) return []
          const z = n.getBoundingClientRect()
          const x = a.right - rect.left,
            y = a.top + a.height / 2 - rect.top,
            end = z.left - rect.left,
            h = z.top + z.height / 2 - rect.top
          const mid = (x + end) / 2
          return [
            {
              from: b.key,
              to: id,
              vote,
              path: `M${x},${y} C${mid},${y} ${mid},${h} ${end},${h}`,
            },
          ]
        })
      })
      draw(result)
    }
    update()
    const observer = new ResizeObserver(update)
    observer.observe(el)
    el.querySelectorAll('button').forEach((n) => observer.observe(n))
    return () => observer.disconnect()
  }, [layout])
  function inspect(c: Read) {
    select(c.tool)
    panel.current?.showModal()
  }
  const duration = last?.verdict && visits.reduce((s, v) => s + (v.ms ?? 0), 0)
  return (
    <section className="mapbox inquiry">
      <div className="line">
        <strong>
          <Activity />
          {replay
            ? 'Replay · ' + (cursor + 1) + ' / ' + visits.length
            : signals.join(' + ') || 'Investigation map'}
        </strong>
        {last?.verdict || replay ? (
          <button
            className="rerun"
            onClick={() => {
              choose('')
              seek(replay ? null : 0)
            }}
          >
            <RotateCcw />
            {replay ? 'End replay' : 'Replay'}
          </button>
        ) : null}
      </div>
      <p className="inow" aria-live="polite">
        {last?.verdict && phase === 'Healthy' && !replay ? 'Last run · ' : ''}
        {describe(nowChecking(frames, phase))}
      </p>
      {!all.length && (
        <div className="iempty">
          <Activity />
          <b>Checks appear as Relay reads evidence</b>
          <p>
            Start a simulation in Fault controls. Select a cause to trace its
            evidence or a check to see the readings.
          </p>
        </div>
      )}
      {!!base.length && (
        <>
          <div className="ilabel">
            {metrics?.lag_min != null
              ? String(metrics.lag_min) +
                ' min lag at alert · ' +
                String(metrics.affected_updates ?? 'Unknown') +
                ' updates affected'
              : 'Initial reads · select to inspect'}
          </div>
          <div className="ibase">
            {base.map((c) => (
              <button key={c.tool} onClick={() => inspect(c)}>
                {describe(c.label)}
              </button>
            ))}
          </div>
        </>
      )}
      {!!branches.length && (
        <>
          <div className="ilabel ititles">
            <span>Possible causes · {branches.length}</span>
            <span>Evidence · {followUp.length} follow-up reads</span>
          </div>
          <div className="igrid" ref={grid}>
            <div>
              {branches.map((b) => {
                const counts = Object.values(b.votes)
                const contrary = counts.filter(
                  (x) => x === 'CONTRADICTS',
                ).length
                const support = counts.filter((x) => x === 'SUPPORTS').length
                const state =
                  b.state === 'lead'
                    ? 'Open lead'
                    : b.state === 'confirmed'
                      ? 'Confirmed'
                      : b.state === 'contradicted'
                        ? 'Ruled out'
                        : last?.verdict
                          ? 'Unresolved'
                          : b.state === 'candidate'
                            ? 'Awaiting proof'
                            : 'Checking'
                return (
                  <button
                    data-branch={b.key}
                    key={b.key}
                    aria-pressed={active?.key === b.key}
                    className={'ibranch ' + b.state}
                    onClick={() => choose(active?.key === b.key ? '' : b.key)}
                  >
                    <span>
                      {state} ·{' '}
                      {b.state === 'lead'
                        ? 'Unverified'
                        : contrary
                          ? contrary + ' against'
                          : support + ' supporting'}
                    </span>
                    {describe(b.title)}
                  </button>
                )
              })}
            </div>
            <svg aria-hidden="true">
              {links.map((l) => (
                <path
                  key={l.from + l.to}
                  d={l.path}
                  stroke={colors[l.vote]}
                  opacity={active && active.key !== l.from ? 0.09 : 0.84}
                  strokeDasharray={l.vote === 'UNKNOWN' ? '4 4' : undefined}
                />
              ))}
            </svg>
            <div>
              {checks.map((c) => {
                const vote = active?.votes[c.tool]
                return (
                  <button
                    data-read={c.tool}
                    key={c.tool}
                    className={'iread ' + (active && !vote ? 'dim' : '')}
                    onClick={() => inspect(c)}
                  >
                    <span style={{ color: vote ? colors[vote] : undefined }}>
                      {vote ? votes[vote] + ' · ' : ''}
                      {c.evidence_id || 'Round ' + c.round} ·{' '}
                      {describe(c.label)}
                    </span>
                    {reading(c)}
                  </button>
                )
              })}
              {!followUp.length && !last?.verdict && (
                <p>Waiting for follow-up reads…</p>
              )}
            </div>
          </div>
          <div className="ikey">
            <span>Supports</span>
            <span>Against</span>
            <span>Unknown</span>
          </div>
          <div className="mapnote">
            {active ? (
              active.state === 'lead' ? (
                <>
                  <b>Investigate next</b>
                  {active.effect}{' '}
                  <button onClick={() => choose('')}>All causes</button>
                </>
              ) : (
                <>
                  <b>
                    {active.proposed ? 'Gemini shortlist' : 'Relay playbook'} ·{' '}
                    {active.domain}
                  </b>
                  Expected signal — {describe(active.effect)}. Compare with{' '}
                  {describe(active.rival.toLowerCase())}.{' '}
                  {active.votes.get_recent_errors === 'CONTRADICTS'
                    ? 'Processing errors showed zero ' +
                      words(active.signal) +
                      '.'
                    : ''}{' '}
                  <button onClick={() => choose('')}>All causes</button>
                </>
              )
            ) : (
              'Select a cause to isolate its evidence. Select a check for readings, purpose and source.'
            )}
          </div>
        </>
      )}
      {review && (
        <div className="mapreview">
          {review.severity && <p>{review.severity}</p>}
          {tests.map((t) => (
            <details key={t.key}>
              <summary>
                Verification · {t.key} ·{' '}
                {t.isolated?.status === 'PERFORMED'
                  ? 'isolated check performed'
                  : 'proof details'}
              </summary>
              {t.path?.length > 0 && <p>{t.path.join(' → ')}</p>}
              {t.issues.map((x) => (
                <p key={x}>{x}</p>
              ))}
              {t.isolated && (
                <>
                  <p>
                    {words(t.isolated.method)} ·{' '}
                    {words(t.isolated.status.toLowerCase())}
                  </p>
                  {Object.entries(t.isolated.result).map(([k, v]) => (
                    <p key={k}>
                      {words(k)} · <b>{String(v)}</b>
                    </p>
                  ))}
                  {t.isolated.limitations.map((x) => (
                    <p key={x}>{x}</p>
                  ))}
                </>
              )}
            </details>
          ))}
          <details>
            <summary>
              Event timeline · {review.timeline.length} observations · UTC
            </summary>
            {review.timeline.map((e) => (
              <div key={e.ids.join()}>
                <b>
                  {utc(e.at)} · {e.role}
                </b>{' '}
                · {e.component}
                {e.ids.map((id) => {
                  const read = all.find((c) => c.evidence_id === id)
                  return (
                    read && (
                      <button key={id} onClick={() => inspect(read)}>
                        {id}
                      </button>
                    )
                  )
                })}
                <p>
                  Collection delay {e.delay_ms} ms · Clock ±{e.uncertainty_ms}{' '}
                  ms
                  {e.overlaps.length
                    ? ' · Order unresolved with ' + e.overlaps.join(', ')
                    : ''}
                </p>
              </div>
            ))}
          </details>
          <details>
            <summary>Dependency paths · {review.edges.length} links</summary>
            {review.edges.map((e, i) => (
              <PathInfo edge={e} key={i} />
            ))}
          </details>
          <details>
            <summary>
              Read audit · {review.audit.length} reads · {review.connector}
            </summary>
            {review.audit.map((a, i) => {
              const c = all.find((r) => r.tool === a.tool)
              return (
                <div key={i}>
                  {a.source ?? review.connector} · {a.status}
                  {a.normalized_status ? ' → ' + a.normalized_status : ''}{' '}
                  {c ? (
                    <button onClick={() => inspect(c)}>
                      {describe(c.label)}
                    </button>
                  ) : (
                    a.tool
                  )}
                </div>
              )
            })}
            <details>
              <summary>Run fingerprints · SHA-256</summary>
              {Object.entries(review.hashes).map(([k, h]) => (
                <p key={k}>
                  {words(k.replace('_sha256', ''))} · <code>{h}</code>
                </p>
              ))}
            </details>
          </details>
        </div>
      )}
      {!!all.length && (
        <div className="ifoot">
          {all.length} reads · {frames.flatMap((v) => v.models ?? []).length}{' '}
          completed model stages
          {duration ? ' · ' + (duration / 1000).toFixed(2) + ' s in nodes' : ''}
        </div>
      )}
      <dialog
        className="idrawer"
        ref={panel}
        onClose={() => select('')}
        aria-labelledby="readtitle"
      >
        {check && (
          <>
            <div className="line">
              <span className="kicker">
                Round {check.round} · {check.evidence_id || words(check.status)}
              </span>
              <button
                aria-label="Close check"
                onClick={() => panel.current?.close()}
              >
                <X />
              </button>
            </div>
            <h2 id="readtitle">{describe(check.label)}</h2>
            <small>
              {check.status === 'ok' ? 'Completed' : words(check.status)}{' '}
              {check.ms != null ? ' · ' + check.ms + ' ms' : ''} ·{' '}
              {check.component}
            </small>
            {check.reason && <p>Rejected observation · {check.reason}</p>}
            {audit && (
              <p>
                {audit.source || review?.connector} · {audit.operation} ·{' '}
                {audit.status}
              </p>
            )}
            {event && (
              <p>
                {event.role} · {utc(event.at)} UTC · ±{event.uncertainty_ms} ms
                · Collected {event.delay_ms} ms later
                {event.overlaps.length
                  ? ' · Order unresolved with ' + event.overlaps.join(', ')
                  : ''}
              </p>
            )}
            <h3>Why this check?</h3>
            {check.rationale && (
              <p>
                <b>Gemini suggestion</b> · {check.rationale}
              </p>
            )}
            <p>
              <b>Relay</b> ·{' '}
              {(purpose[check.tool] && describe(purpose[check.tool])) ||
                (check.targets.length
                  ? 'This read tests ' +
                    check.targets.length +
                    ' possible cause' +
                    (check.targets.length === 1 ? '' : 's') +
                    '. Relay ranked it by how well it separates explanations, reliability and cost.'
                  : 'Selected for additional evidence.')}
            </p>
            {check.targets.map((t) => (
              <p key={t}>• {describe(t)}</p>
            ))}
            {check.suggested && !check.rationale && (
              <small>
                Also suggested by Gemini. No individual explanation returned.
              </small>
            )}
            <h3>Observed values</h3>
            {check.status === 'ok' ? (
              <dl>
                {rows(check.values ?? {}).map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p>
                {check.status === 'reading'
                  ? 'Waiting for the source.'
                  : 'No usable observation. This check cannot establish a cause.'}
              </p>
            )}
            <h3>Effect on the investigation</h3>
            {branches.some((b) => b.votes[tool]) ? (
              branches
                .filter((b) => b.votes[tool])
                .map((b) => (
                  <p key={b.key}>
                    <b>{votes[b.votes[tool]]}</b> · {describe(b.title)}
                  </p>
                ))
            ) : (
              <p>
                {frames.find((v) => v.node === 'classify')?.steps?.[0]
                  ?.detail || 'Waiting for assessment.'}
              </p>
            )}
            {next.length > 0 && (
              <>
                <h3>Next round</h3>
                <p>{next.map((x) => x.label).join(' · ')}</p>
              </>
            )}
            {!!edges.length && (
              <details>
                <summary>Dependency provenance · {edges.length} links</summary>
                {edges.map((e, i) => (
                  <PathInfo key={i} edge={e} />
                ))}
              </details>
            )}
            <h3>Source</h3>
            <p>{check.source || check.tool}</p>
            <small>
              {check.tool} · {check.event_time}
            </small>
            {locate && (
              <button
                className="primary wide"
                onClick={() => {
                  panel.current?.close()
                  locate(check)
                }}
              >
                Show in production flow <ArrowRight />
              </button>
            )}
          </>
        )}
      </dialog>
    </section>
  )
}
