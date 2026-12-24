import { useState, useEffect } from 'react'
import {
  Activity,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Clock,
  Download,
  History,
  LogOut,
  Pause,
  Play,
  Radio,
  Route,
  TriangleAlert,
} from 'lucide-react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { Monitor } from './ConnectDatabase'
import DemoMap from './DemoMap'
import { age, clock } from './demoFormat'
import './demo.css'

const tabs = [
  ['Live flow', Radio],
  ['Investigation', Activity],
  ['Run history', History],
  ['Playbook', BookOpen],
] as const
type Report = Monitor['reports'][number]

function Trend({ m }: { m: Monitor }) {
  const last = m.samples.at(-1)
  return (
    <section className="card trend">
      <div className="line">
        <h3>
          <Activity /> Data freshness
        </h3>
        <small>Target ≤ {m.seconds}s</small>
      </div>
      <div className="demoStats">
        {last?.scanAge != null && (
          <div>
            <small>Incoming scans</small>
            <b>{age(last.scanAge)}</b>
          </div>
        )}
        <div>
          <small>Tracking lag</small>
          <b className={(last?.age ?? 0) > m.seconds ? 'delayed' : ''}>
            {age(last?.age)}
          </b>
        </div>
        <div>
          <small>Last published</small>
          <b>{clock(last?.latest)}</b>
        </div>
      </div>
      <ResponsiveContainer width="100%" height={145} minWidth={0}>
        <LineChart
          data={m.samples}
          margin={{ left: -20, right: 24, top: 6, bottom: 0 }}
        >
          <CartesianGrid vertical={false} stroke="#eeeaf4" />
          <XAxis
            dataKey="at"
            tickFormatter={clock}
            minTickGap={32}
            tickLine={false}
            axisLine={false}
            fontSize={11}
          />
          <YAxis
            unit="s"
            domain={[0, (n: number) => Math.ceil(Math.max(n, m.seconds) * 1.2)]}
            tickLine={false}
            axisLine={false}
            fontSize={11}
          />
          <Tooltip
            labelFormatter={(value) => clock(String(value))}
            formatter={(v) => age(Number(v))}
          />
          <ReferenceLine y={m.seconds} stroke="#d16e38" strokeDasharray="5 4" />
          <Line
            dataKey="scanAge"
            name="Incoming scans"
            stroke="#119c85"
            strokeWidth={2.5}
            dot={false}
            isAnimationActive={false}
          />
          <Line
            dataKey="age"
            name="Tracking lag"
            stroke="#7437c2"
            strokeWidth={2.5}
            dot={{ r: 2 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
      <div className="demoKey">
        {last?.scanAge != null && <span>Incoming scans</span>}
        <span>Tracking lag</span>
        <span>Target</span>
      </div>
    </section>
  )
}

function Controls({ m, down }: { m: Monitor; down: boolean }) {
  const [pending, setPending] = useState(false)
  const [warning, warn] = useState('')
  useEffect(() => {
    if (!pending) return
    const id = setTimeout(() => {
      setPending(false)
      warn('Change not confirmed. Check the publisher and try again.')
    }, 16000)
    return () => clearTimeout(id)
  }, [pending])
  async function toggle() {
    const action = m.stalled ? 'resume' : 'stall'
    setPending(true)
    warn('')
    try {
      const r = await fetch('http://127.0.0.1:8095/api/demo/feed/' + action, {
        method: 'POST',
        headers: { 'X-Relay-Demo': 'local' },
        redirect: 'error',
        signal: AbortSignal.timeout(6000),
      })
      if (!r.ok) throw Error()
    } catch {
      setPending(false)
      warn('Could not update the local feed. Check the demo API.')
    }
  }
  const active = m.reports.find((r) => !r.recovered)
  const late = (m.samples.at(-1)?.age ?? 0) > m.seconds
  const local = m.controls && location.origin === 'http://127.0.0.1:5175'
  return (
    <aside>
      <section className="card controls">
        <h3>
          <TriangleAlert />
          {local ? 'Fault controls' : 'Demo scenario'}
        </h3>
        <p>
          Pause tracking updates while hub scans continue arriving. Relay checks
          the database independently every five seconds.
        </p>
        {local && (
          <>
            <div className="line">
              <b>Publisher</b>
              <span className={'phase ' + (m.stalled ? 'alert' : '')}>
                <i />
                {m.stalled == null
                  ? 'Unknown'
                  : m.stalled
                    ? 'Stalled'
                    : 'Running'}
              </span>
            </div>
            <button
              className="primary"
              disabled={pending || m.stalled == null || down}
              onClick={toggle}
            >
              {m.stalled ? <Play /> : <Pause />}
              {pending
                ? 'Waiting for publisher…'
                : m.stalled
                  ? 'Resume publishing'
                  : 'Stall publishing'}
            </button>
            {warning && <p role="alert">{warning}</p>}
            <small>
              Local sandbox only · Allow one polling cycle for changes.
            </small>
          </>
        )}
      </section>
      <section className="card progressPanel">
        <h3>
          <Activity /> Detection stages
        </h3>
        {[
          ['Observe', 'Read the latest publication time', !!m.samples.length],
          [
            'Detect',
            'Two readings above ' + m.seconds + ' seconds',
            late || !!active,
          ],
          ['Investigate', 'Compare schema and freshness', !!active],
          [
            'Verify recovery',
            'Two fresh reads after output advances',
            m.status === 'Verifying recovery' ||
              (!!m.reports[0]?.recovered && !late),
          ],
        ].map(([label, text, done]) => (
          <div
            className={'demoStep ' + (done && !down ? 'done' : '')}
            key={String(label)}
          >
            <CheckCircle2 />
            <div>
              <b>{label}</b>
              <small>{text}</small>
            </div>
          </div>
        ))}
      </section>
    </aside>
  )
}

function Findings({ report }: { report: Report }) {
  return (
    <section className="card diagnosis">
      <div className="line">
        <h3>Stale tracking output</h3>
        <a
          className="outline"
          download={'relay-' + report.id + '.json'}
          href={
            'data:application/json;charset=utf-8,' +
            encodeURIComponent(JSON.stringify(report, null, 2))
          }
        >
          <Download /> Export report
        </a>
      </div>
      <p>
        Opened {new Date(report.opened).toLocaleString()} ·{' '}
        {report.recovered
          ? 'Recovered ' + new Date(report.recovered).toLocaleString()
          : 'Open'}
      </p>
      <b>Root cause · {report.cause}</b>
      <p>{report.action}</p>
      {report.checks.map(([name, why, result]) => (
        <div className="demoRow" key={name}>
          <strong>{name}</strong>
          <span>{why}</span>
          <b>{result}</b>
        </div>
      ))}
      {[...report.evidence, ...(report.verification ?? [])].map((e) => (
        <div className="demoRow" key={e.at}>
          <b>{clock(e.at)}</b>
          <span>Published {clock(e.latest)}</span>
          <b>{age(e.age)} lag</b>
        </div>
      ))}
    </section>
  )
}

export default function DemoDashboard({
  m,
  error,
}: {
  m: Monitor
  error: string
}) {
  const [tab, setTab] = useState(0)
  const [selected, select] = useState('')
  const report = m.reports.find((r) => r.id === selected) ?? m.reports[0]
  const down = !!error || m.overdue || m.paused || !m.checks?.length
  const current = m.reports.find((r) => !r.recovered)
  const status = error
    ? 'Disconnected'
    : m.overdue
      ? 'Worker overdue'
      : m.status
  const view = (n: number) => {
    setTab(n)
    select('')
    window.scrollTo(0, 0)
  }
  return (
    <div className="demoPortal">
      <header>
        <div className="bar">
          <div className="brand">
            <img src="/relay.svg" width="37" alt="" />
            Relay
          </div>
          <nav>
            {tabs.map(([name, Icon], i) => (
              <button
                key={name}
                className={tab === i ? 'active' : ''}
                onClick={() => view(i)}
              >
                <Icon />
                {name}
              </button>
            ))}
          </nav>
          <button
            className="outline leave"
            onClick={() => location.assign('/')}
          >
            <LogOut /> Exit demo
          </button>
        </div>
      </header>
      <main className="live">
        <div className="line liveheading">
          <div>
            <span className="kicker">
              <Radio />
              Live demo · PostgreSQL
            </span>
            <h1>
              {
                [
                  'Shipment control room',
                  'Freshness investigation',
                  'Investigation history',
                  'Shipment playbook',
                ][tab]
              }
            </h1>
          </div>
          <span
            role="status"
            className={
              'phase ' +
              (down || status === 'Stale output'
                ? 'bad'
                : status === 'Healthy' || status === 'Recovered'
                  ? ''
                  : 'alert')
            }
          >
            <i />
            {status}
          </span>
        </div>
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        {tab === 0 && current && (
          <button className="demoIncident" onClick={() => view(1)}>
            <TriangleAlert /> Tracking incident · opened {clock(current.opened)}{' '}
            <strong>View investigation</strong>
            <ArrowRight />
          </button>
        )}
        {tab < 2 && (
          <>
            <div className="flowtoggle" role="group" aria-label="Graph view">
              <button aria-pressed={tab === 0} onClick={() => view(0)}>
                <Route />
                Production flow
              </button>
              <button aria-pressed={tab === 1} onClick={() => view(1)}>
                <Activity />
                Investigation map
              </button>
            </div>
            <div className="livegrid">
              <div className="demoBody">
                <DemoMap m={m} key={tab} investigate={tab === 1} down={down} />
                {tab === 0 ? (
                  <Trend m={m} />
                ) : (
                  <section className="card">
                    <h3>Latest checks · {clock(m.attempt)}</h3>
                    {m.checks?.map(([name, why, result]) => (
                      <div className="demoRow" key={name}>
                        <b>{name}</b>
                        <span>{why}</span>
                        <b>{result}</b>
                      </div>
                    ))}
                  </section>
                )}
              </div>
              <Controls key={String(m.stalled)} m={m} down={down} />
            </div>
          </>
        )}
        {tab === 0 && (
          <section className="card reads">
            <div className="line">
              <h3>
                <Clock />
                Database activity
              </h3>
              <small>Latest successful reads · Local time</small>
            </div>
            {m.samples
              .slice(-6)
              .reverse()
              .map((s) => (
                <div key={s.at} className="demoRow">
                  <b>{clock(s.at)}</b>
                  <span>Tracking published at {clock(s.latest)}</span>
                  <b className={(s.age ?? 0) > m.seconds ? 'delayed' : ''}>
                    {age(s.age)} lag
                  </b>
                </div>
              ))}
          </section>
        )}
        {tab === 2 && (
          <section className="card">
            {m.reports.map((r) => (
              <button
                key={r.id}
                className="historyRow"
                aria-pressed={report?.id === r.id}
                onClick={() => select(r.id)}
              >
                <History /> {new Date(r.opened).toLocaleString()} · Stale
                tracking output <b>{r.recovered ? 'Recovered' : 'Open'}</b>
                <ArrowRight />
              </button>
            ))}
            {!report && <p>No recorded incidents in this demo session.</p>}
          </section>
        )}
        {(tab === 1 || tab === 2) && report && (
          <div className="reads">
            <span className="kicker">
              {tab === 1 ? 'Latest incident' : 'Selected incident'}
            </span>
            <Findings report={report} />
          </div>
        )}
        {tab === 1 && !report && (
          <section className="card reads">
            Watching for two consecutive late readings. Evidence will appear
            here when an incident opens.
          </section>
        )}
        {tab === 3 && (
          <section className="card guide">
            <h2>Delayed shipment tracking</h2>
            <h3>1 · Establish the baseline</h3>
            <p>
              Check the chart for advancing timestamps. The synthetic shipment
              writer normally publishes every five seconds.
            </p>
            <h3>2 · Stop publication</h3>
            <p>
              Use Stall publishing in the local demo or pause the writer in the
              demo database. Wait for two consecutive readings above {m.seconds}{' '}
              seconds. Healthy scans alongside late output narrow the
              investigation to publication.
            </p>
            <h3>3 · Review the evidence</h3>
            <p>
              Open the investigation map. Inspect permissions, schema and lag.
              Request writer logs before assigning a root cause.
            </p>
            <h3>4 · Verify recovery</h3>
            <p>
              Resume publishing. Look for two fresh readings after the output
              timestamp advances. Open Run history to export the evidence.
            </p>
            <button className="primary" onClick={() => view(0)}>
              Open live flow <ArrowRight />
            </button>
          </section>
        )}
      </main>
    </div>
  )
}
