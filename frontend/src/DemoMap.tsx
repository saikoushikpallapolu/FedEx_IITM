import { age, clock } from './demoFormat'
import { useState, useEffect, useRef } from 'react'
import {
  Activity,
  Clock,
  Database,
  FileCheck,
  FileSearch,
  GitBranch,
  KeyRound,
  Maximize2,
  Minimize2,
  Radio,
  ScanLine,
  ShieldCheck,
  Truck,
  type LucideIcon,
} from 'lucide-react'
import type { Monitor } from './ConnectDatabase'

type Point = [string, string, string, LucideIcon, number, number, string]

export default function DemoMap({
  m,
  investigate,
  connected = false,
  down,
}: {
  m: Monitor
  investigate: boolean
  connected?: boolean
  down: boolean
}) {
  const pane = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (pane.current)
      pane.current.scrollLeft =
        pane.current.scrollWidth - pane.current.clientWidth
  }, [])
  const [focus, select] = useState<number>()
  const [big, expand] = useState(false)
  useEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') expand(false)
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [])
  const last = m.samples.at(-1)
  const open = m.reports.find((r) => !r.recovered)
  const verifying = m.status === 'Verifying recovery'
  const late = last?.age != null && last.age > m.seconds
  const tone = down
    ? 'idle'
    : late && open
      ? 'origin'
      : late || verifying || last?.age == null || last.age < 0
        ? 'risk'
        : 'ok'
  const current = m.checks ?? []
  const check = (i: number) => current[i]?.[2] ?? 'Unavailable'
  const scans = m.graph.nodes.find((n) => n.name === 'scans')
  const linked = m.graph.edges.some(
    ([a, b]) => a === m.target.node && b === scans?.id,
  )
  const scanTone =
    last?.scanAge == null ? 'idle' : last.scanAge > m.seconds ? 'risk' : 'ok'
  const access: Point = [
    'Observer',
    check(0) === 'Passed' ? 'Read only' : 'Check access',
    current[0]?.join(' · ') ?? 'Waiting for access check',
    KeyRound,
    110,
    63,
    check(0) === 'Passed' ? 'ok' : 'risk',
  ]
  const schema: Point = [
    'Schema',
    check(1) === 'Matched' ? 'Matched' : 'Check scope',
    check(1),
    FileCheck,
    335,
    63,
    check(1) === 'Matched' ? 'ok' : 'risk',
  ]
  const output: Point = [
    'Tracking',
    age(last?.age) + ' lag',
    m.target.label + ' · Latest visible publication at ' + clock(last?.latest),
    Truck,
    560,
    182,
    tone,
  ]
  const monitor: Point = [
    'Lag monitor',
    m.seconds + 's target',
    'Two consecutive late reads open a freshness incident.',
    Activity,
    785,
    182,
    tone === 'origin' ? 'risk' : tone,
  ]
  const flow: Point[] = [
    access,
    schema,
    [
      'PostgreSQL',
      m.graph.nodes.length + ' objects',
      'Dedicated shipment sandbox. Relay uses a read-only observer.',
      Database,
      110,
      182,
      down ? 'idle' : 'ok',
    ],
    [
      'Hub scans',
      last?.scanAge == null ? 'Table visible' : age(last.scanAge) + ' lag',
      'relay_lab.scans.received_at · ' +
        (linked
          ? 'Tracking updates reference scan IDs.'
          : 'No visible foreign key.'),
      ScanLine,
      335,
      182,
      scanTone,
    ],
    output,
    monitor,
    [
      'Relationship',
      linked ? 'Foreign key' : 'Unverified',
      'A declared constraint describes a relationship. It does not measure throughput.',
      GitBranch,
      335,
      301,
      'idle',
    ],
    [
      'Latest read',
      clock(last?.at),
      'Most recent successful timestamp query in local time.',
      Clock,
      560,
      301,
      'idle',
    ],
    [
      'Recovery',
      open
        ? verifying
          ? 'Verifying'
          : 'Waiting'
        : m.reports.length
          ? 'Verified'
          : 'On standby',
      'The timestamp must advance and pass two fresh checks against the baseline.',
      ShieldCheck,
      785,
      301,
      open ? 'risk' : m.reports.length ? 'ok' : 'idle',
    ],
  ]
  const publisher = open?.checks.find(c => c[0] === 'Publisher')
  const detection: Point[] = [
    [
      'Read access',
      check(0) === 'Passed' ? 'Passed' : 'Check access',
      access[2],
      KeyRound,
      110,
      182,
      access[6],
    ],
    ['Schema', schema[1], schema[2], FileCheck, 335, 63, schema[6]],
    ['Freshness', age(last?.age) + ' lag', check(2), Clock, 335, 182, tone],
    [
      'Scan age',
      age(last?.scanAge),
      'Latest incoming scan age. The scan and output readings share one database.',
      ScanLine,
      335,
      301,
      scanTone,
    ],
    [
      'Detection',
      open ? 'Incident open' : late ? '1 of 2 late' : 'Watching',
      open
        ? 'Two late observations recorded at ' +
          open.evidence.map((e) => clock(e.at)).join(' and ')
        : monitor[2],
      Activity,
      560,
      182,
      tone,
    ],
    [
      publisher ? 'Publisher' : 'Job logs',
      publisher?.[2] ?? 'Unavailable',
      publisher?.[1] ?? 'No external logs or independent application telemetry are connected.',
      FileSearch,
      560,
      63,
      'idle',
    ],
    [
      'Root cause',
      open ? (publisher && open.cause.startsWith('Publishing paused') ? 'Paused' : 'Unverified') : 'No active case',
      open?.cause ?? 'Only active cases are evaluated here.',
      GitBranch,
      785,
      182,
      open ? 'suspect' : 'idle',
    ],
    flow[8],
  ]
  if (connected) {
    const table = m.graph.nodes.find((n) => n.id === m.target.node)
    const column = table?.columns.find((c) => c.id === m.target.id)
    const short = (str: string) =>
      str.length > 13 ? str.slice(0, 12) + '…' : str
    const relations = m.graph.edges.filter(
      ([a, b]) => a === m.target.node || b === m.target.node,
    )
    flow[2][2] = 'Visible tables and views in the approved database scope.'
    flow[3] = [
      short(table?.name ?? 'Table'),
      (table?.columns.length ?? 0) +
        (table?.columns.length === 1 ? ' column' : ' columns'),
      table
        ? table.schema +
          '.' +
          table.name +
          ' · ' +
          table.columns.map((c) => c.name).join(', ')
        : m.target.label,
      Database,
      335,
      182,
      'idle',
    ]
    flow[4] = [
      short(column?.name ?? 'Timestamp'),
      age(last?.age) + ' lag',
      m.target.label + ' · Latest visible timestamp ' + clock(last?.latest),
      Clock,
      560,
      182,
      tone,
    ]
    flow[6] = [
      'Relationships',
      relations.length + ' declared',
      relations
        .map(
          ([a, b]) =>
            m.graph.nodes.find((n) => n.id === a)?.name +
            ' references ' +
            m.graph.nodes.find((n) => n.id === b)?.name,
        )
        .join(' · ') || 'No visible foreign keys for this table.',
      GitBranch,
      335,
      301,
      'idle',
    ]
    detection[3] = [
      'Latest read',
      clock(last?.at),
      m.target.label + ' · Most recent successful sample.',
      Clock,
      335,
      301,
      'idle',
    ]
  }
  const nodes = investigate ? detection : flow
  const edges = investigate
    ? [
        [0, 1],
        [0, 2],
        [0, 3],
        [1, 4],
        [2, 4],
        [3, 4],
        [4, 6],
        [5, 6],
        [6, 7],
      ]
    : [
        [0, 2],
        [1, 3],
        [2, 3],
        [3, 4],
        [4, 5],
        [6, 3],
        [7, 4],
        [5, 8],
      ]
  const active = focus ?? 4
  return (
    <section
      className={
        'mapbox network ' + (big ? 'big ' : '') + (down ? 'stale' : '')
      }
    >
      <div className="line">
        <strong>
          <Radio />
          {investigate
            ? 'Freshness investigation'
            : connected
              ? 'Database flow'
              : 'Shipment data flow'}
        </strong>
        <button onClick={() => expand(!big)}>
          {big ? <Minimize2 /> : <Maximize2 />}
          {big ? 'Collapse' : 'Expand'}
        </button>
      </div>
      <div className="networkScroll" ref={pane}>
        <svg
          className="topology"
          viewBox="0 0 895 365"
          role="group"
          aria-label="Select a node for details"
        >
          <defs>
            <marker
              id="demoArrow"
              viewBox="0 0 8 8"
              markerWidth="5"
              markerHeight="5"
              refX="7"
              refY="4"
              orient="auto"
            >
              <path d="M0 0L8 4L0 8Z" fill="context-stroke" />
            </marker>
          </defs>
          {edges.map(([a, b]) => {
            const [, , , , x, y, from] = nodes[a],
              [, , , , u, v, to] = nodes[b]
            const sign = Math.sign(v - y)
            const d =
              x === u
                ? 'M' + x + ' ' + (y + sign * 35) + 'V' + (v - sign * 36)
                : 'M' +
                  (x + 86) +
                  ' ' +
                  y +
                  ' C' +
                  (x + 122) +
                  ' ' +
                  y +
                  ' ' +
                  (u - 122) +
                  ' ' +
                  v +
                  ' ' +
                  (u - 87) +
                  ' ' +
                  v
            const color = from === 'idle' || to === 'idle' ? 'idle' : to
            return (
              <g key={a + '-' + b} className={'wire ' + color}>
                <path d={d} markerEnd="url(#demoArrow)" />
                {color === 'ok' && <path d={d} className="travel" />}
              </g>
            )
          })}
          {nodes.map(([name, value, , Icon, x, y, color], i) => (
            <g
              key={name}
              transform={'translate(' + x + ' ' + y + ')'}
              role="button"
              tabIndex={0}
              aria-label={name + ' · ' + value}
              aria-pressed={active === i}
              className={'vertex ' + color + (active === i ? ' focused' : '')}
              onClick={() => select(i)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault()
                  select(i)
                }
              }}
            >
              <rect x="-85" y="-34" width="170" height="68" rx="13" />
              <Icon x={-72} y={-11} width={22} height={22} />
              <text x="-41" y="-5">
                {name}
              </text>
              <text x="-41" y="16">
                {value}
              </text>
              {color === 'origin' && <circle cx="74" cy="-26" r="5" />}
            </g>
          ))}
        </svg>
      </div>
      <div className="legend graphkey">
        <span>Normal</span>
        <span>Inspect</span>
        <span>Observed error</span>
        <span>Stale output</span>
        <span>At risk</span>
        <span>Context</span>
      </div>
      <div className="mapnote">
        <b>{nodes[active][0]}</b>
        {nodes[active][2]}
      </div>
      <div className="mapcaption">
        <span className="demoSwipe">Swipe across the map · </span>Select a node
        to inspect it ·{' '}
        {investigate
          ? 'Checks use one database source'
          : connected
            ? 'Approved scope and declared dependencies'
            : 'Demo workflow and declared dependencies'}{' '}
        · Times shown locally
      </div>
    </section>
  )
}
