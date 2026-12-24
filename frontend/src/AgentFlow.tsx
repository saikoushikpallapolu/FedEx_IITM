import type { EvidenceFrame } from './InvestigationMap'
import { useEffect, useState } from 'react'
import { Sparkles, Workflow, RotateCcw } from 'lucide-react'
import './agent.css'

export type ModelCall = {
  attempts?: number
  retry_reason?: string
  purpose: string
  model: string
  status: string
  summary?: string
  error?: string
  candidates?: string[]
  checks?: string[]
  recommendations?: string[]
  gaps?: string[]
  total_tokens?: number
  elapsed_ms?: number
}
export type Review = {
  unsupported_claims?: string[]
  rejected_rival_claims?: string[]
  temporal_inconsistencies?: string[]
  contradicting_evidence_ids?: string[]
}
type Step = { step: string; detail: string }
export type Visit = EvidenceFrame & {
  node: string
  status: string
  ms?: number
  steps?: Step[]
  decision?: string
  models?: ModelCall[]
}
export function Responses({
  calls,
  trace = [],
  pending = false,
  requested = false,
  reviews = [],
}: {
  calls: ModelCall[]
  trace?: Step[]
  pending?: boolean
  requested?: boolean
  reviews?: Review[]
}) {
  if (!calls.length && !requested) return null
  const attempts = calls.reduce((total, c) => total + (c.attempts ?? 1), 0)
  return (
    <section className="card responses">
      <div className="line">
        <h3>
          <Sparkles />
          Gemini responses
        </h3>
        <small>
          {calls.filter((c) => c.status === 'ok').length} received ·{' '}
          {attempts} {attempts === 1 ? 'request' : 'requests'}
        </small>
      </div>
      {!calls.length && (
        <p>
          {pending
            ? 'Waiting for Gemini planning output…'
            : 'No Gemini call was recorded for this investigation.'}
        </p>
      )}
      <div className="answers">
        {calls.map((c, i) => {
          const plan = c.purpose === 'plan'
          const old = trace.find(
            (x) =>
              x.step ===
              (plan ? 'Gemini · proposed checks' : 'Gemini · review returned'),
          )
          return (
            <article key={i}>
              <strong>{plan ? 'Investigation plan' : 'Evidence review'}</strong>
              <small>
                {c.model}
                {(c.attempts ?? 1) > 1 && ' · Retried after ' + c.retry_reason}
                {c.elapsed_ms != null &&
                  ' · ' + (c.elapsed_ms / 1000).toFixed(2) + ' s'}
                {c.total_tokens != null && ' · ' + c.total_tokens + ' tokens'}
              </small>
              {c.status !== 'ok' ? (
                <p>
                  Gemini unavailable ({c.error || 'no usable response'}). Relay
                  used local checks.
                </p>
              ) : (
                <>
                  <p>
                    {c.summary ||
                      (old?.detail && old.detail !== '[]'
                        ? old.detail
                        : 'No written summary returned.')}
                  </p>
                  {c.checks?.length ? (
                    <p>
                      <b>Suggested checks</b> ·{' '}
                      {c.checks
                        .map((x) => x.replace(/^get_/, '').replaceAll('_', ' '))
                        .join(', ')}
                    </p>
                  ) : null}
                  {c.candidates?.length ? (
                    <details>
                      <summary>Possible causes ({c.candidates.length})</summary>
                      {c.candidates.map((x, j) => (
                        <p key={j}>{x}</p>
                      ))}
                    </details>
                  ) : null}
                  {c.gaps?.map((x, j) => (
                    <p key={j}>
                      <b>Missing evidence</b> · {x}
                    </p>
                  ))}
                  {c.recommendations?.map((x, j) => (
                    <p key={j}>
                      <b>Next check</b> · {x}
                    </p>
                  ))}
                </>
              )}
            </article>
          )
        })}
      </div>
      {reviews
        .flatMap((r) => r.rejected_rival_claims ?? [])
        .map((claim, i) => (
          <p key={i}>
            <b>Ruled out by evidence</b> · {claim.replace(/^[^|]+\|\s*/, '')}
          </p>
        ))}
      {reviews.map((review, i) => {
        const flags = [
          ...(review.unsupported_claims ?? []).map(
            (x) => 'Unsupported claim · ' + x.replace(/^[^|]+\|\s*/, ''),
          ),
          ...(review.temporal_inconsistencies ?? []).map(
            (x) => 'Timing conflict · ' + x,
          ),
          ...(review.contradicting_evidence_ids ?? []).map(
            (x) => 'Contradicting evidence · ' + x,
          ),
        ]
        return flags.length ? (
          <div className="notice" key={i}>
            <strong>
              Review flags · Relay requires these to be resolved before
              confirming a cause.
            </strong>
            {flags.map((x, j) => (
              <p key={j}>{x}</p>
            ))}
          </div>
        ) : null
      })}
      {calls.length > 0 && (
        <small>
          Gemini advises. Relay checks the evidence and issues the diagnosis.
        </small>
      )}
    </section>
  )
}

const stages: [string, string, number, number, string][] = [
  [
    'observe',
    'Observe',
    15,
    26,
    'Read initial metrics, dependencies and errors.',
  ],
  [
    'classify',
    'Classify',
    188,
    26,
    'Compare tracking lag against an independent monitor. A false alarm goes straight to the report.',
  ],
  [
    'hypothesize',
    'Hypothesize',
    361,
    26,
    'Shortlist competing causes using playbooks and optional Gemini suggestions.',
  ],
  [
    'plan',
    'Plan checks',
    534,
    26,
    'Choose the next useful read or proceed to verification.',
  ],
  [
    'collect',
    'Collect',
    534,
    175,
    'Read selected sources in parallel and return to planning.',
  ],
  [
    'verify',
    'Verify',
    188,
    175,
    'Apply proof gates, challenge alternatives and reopen if more checks are needed.',
  ],
  [
    'report',
    'Report',
    15,
    175,
    'Publish supported causes or identify unresolved gaps.',
  ],
]
const paths = [
  ['observe', 'classify', 'M155 60H188'],
  ['classify', 'hypothesize', 'M328 60H361'],
  ['hypothesize', 'plan', 'M501 60H534'],
  ['plan', 'collect', 'M568 94V175'],
  ['collect', 'plan', 'M640 175V94'],
  ['plan', 'verify', 'M534 78 Q520 78 520 94V193 Q520 209 504 209H328'],
  [
    'verify',
    'plan',
    'M260 175V150 Q260 134 276 134H476 Q490 134 490 120V13 Q490 5 502 5H602 Q614 5 614 26',
  ],
  ['verify', 'report', 'M188 209H155'],
  ['classify', 'report', 'M212 94V115 Q212 134 195 134H101 Q85 134 85 150V175'],
]
export function AgentFlow({
  visits,
  phase,
}: {
  visits: Visit[]
  phase: string
}) {
  const [cursor, seek] = useState<number | null>(null)
  const [inspect, pick] = useState<string>('')
  const replay = cursor !== null
  useEffect(() => {
    if (cursor === null) return
    const t = window.setTimeout(
      () => seek(cursor + 1 >= visits.length ? null : cursor + 1),
      850,
    )
    return () => window.clearTimeout(t)
  }, [cursor, visits.length])
  const shown = visits.slice(0, cursor === null ? visits.length : cursor + 1)
  const last = shown.at(-1)
  const focus = inspect || last?.node || 'observe'
  const info = stages.find((x) => x[0] === focus)!
  const current = shown.filter((v) => v.node === focus).at(-1)
  const status = replay
    ? 'Replay · slowed down'
    : last?.status === 'running'
      ? 'Executing'
      : phase === 'Interrupted'
        ? 'Interrupted'
        : last
          ? 'Recorded run'
          : 'Waiting for a tracking alert'
  return (
    <section className="mapbox agent">
      <div className="line">
        <strong>
          <Workflow />
          Technical trace · LangGraph · {status}
        </strong>
        {last && phase !== 'Investigating' && (
          <button
            onClick={() => {
              pick('')
              seek(replay ? null : 0)
            }}
          >
            <RotateCcw />
            {replay ? 'End replay' : 'Replay'}
          </button>
        )}
      </div>
      <div className="agentcanvas">
        <svg
          viewBox="0 0 690 258"
          aria-label="Investigation workflow. Select a stage to inspect it."
        >
          <defs>
            {['idle', 'used', 'current'].map((k, i) => (
              <marker
                key={k}
                id={'tip-' + k}
                markerWidth="6"
                markerHeight="6"
                refX="5.5"
                refY="3"
                orient="auto"
              >
                <path
                  d="M0 0L6 3L0 6Z"
                  fill={['#837698', '#60dac0', '#d2adff'][i]}
                />
              </marker>
            ))}
          </defs>
          {paths.map(([a, b, d]) => {
            const used = shown.some(
              (v, i) => v.node === b && shown[i - 1]?.node === a,
            )
            const active =
              shown.at(-2)?.node === a &&
              last?.node === b &&
              (replay || last.status === 'running')
            const state = active ? 'current' : used ? 'used' : 'idle'
            return (
              <path
                key={a + b}
                d={d}
                fill="none"
                className={state}
                markerEnd={'url(#tip-' + state + ')'}
              />
            )
          })}
          <g className="routes">
            <text x="96" y="126">
              False alarm
            </text>
            <text x="309" y="126">
              Reopen
            </text>
            <text x="361" y="201">
              Check proof
            </text>
            <text x="645" y="140">
              Loop
            </text>
          </g>
          {stages.map(([id, title, x, y]) => {
            const history = shown.filter((v) => v.node === id)
            const v = history.at(-1)
            const state =
              v?.status === 'failed'
                ? 'failed'
                : v?.status === 'running' || (replay && last?.node === id)
                  ? 'running'
                  : v
                    ? 'done'
                    : 'waiting'
            const ms = history.reduce((n, h) => n + (h.ms ?? 0), 0)
            return (
              <g
                key={id}
                transform={`translate(${x},${y})`}
                className={'stage ' + state}
                role="button"
                tabIndex={0}
                aria-pressed={focus === id}
                onClick={() => pick(id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    pick(id)
                  }
                }}
              >
                <rect width="140" height="68" rx="13" />
                <circle cx="15" cy="23" r="4" />
                <text x="26" y="28">
                  {title}
                </text>
                <text className="sub" x="13" y="51">
                  {state === 'done'
                    ? `${history.length}× · ${ms.toFixed(1)} ms`
                    : state === 'running'
                      ? replay
                        ? 'Replay'
                        : 'Running…'
                      : state === 'failed'
                        ? 'Failed'
                        : last?.node === 'report'
                          ? 'Skipped'
                          : 'Pending'}
                </text>
              </g>
            )
          })}
        </svg>
      </div>
      <div className="mapnote">
        <b>{info[1]}</b>
        {current?.decision || current?.steps?.at(-1)?.detail || info[4]}
        {inspect && <button onClick={() => pick('')}>Follow run</button>}
      </div>
      <div className="agentpath">
        {shown.length
          ? shown.map((v, i) => (
              <span key={i}>
                {i ? ' → ' : ''}
                {stages.find((t) => t[0] === v.node)?.[1]}
              </span>
            ))
          : 'Select a stage to see its role. Simulate a fault to watch the route.'}
      </div>
    </section>
  )
}
