import { lazy, Suspense, useEffect, useState, type FormEvent } from 'react'
import { Activity, Database, ArrowRight, ShieldCheck } from 'lucide-react'
import './connect.css'

const DemoDashboard = lazy(() => import('./DemoDashboard'))

type Table = {
  id: number
  schema: string
  name: string
  kind: string
  columns: {
    id: string
    name: string
    type: string
    primary: boolean
    indexed: boolean
  }[]
}
type Graph = { nodes: Table[]; edges: number[][] }
type Target = { id: string; node: number; label: string }
type Preview = { graph: Graph; targets: Target[]; preview: string }
type Sample = {
  scanAge?: number | null
  at: string
  latest: string | null
  age: number | null
}
type Check = [string, string, string]
type Report = {
  id: string
  opened: string
  target: Target
  review: string
  verification?: Sample[]
  recovered?: string
  checks: Check[]
  cause: string
  action: string
  evidence: Sample[]
}
export type Monitor = {
  id: string
  status: string
  paused: boolean
  overdue: boolean
  controls?: boolean
  stalled?: boolean
  graph: Graph
  target: Target
  seconds: number
  expires: string | null
  samples: Sample[]
  checks: Check[]
  reports: Report[]
  attempt: string
}
const api = import.meta.env.VITE_RELAY_API
const auth = import.meta.env.VITE_SUPABASE_URL
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
const date = (d?: string | null) => (d ? new Date(d).toLocaleString() : '—')

async function request(
  path: string,
  token: string,
  body?: object,
  method = body ? 'POST' : 'GET',
) {
  const r = await fetch(api + '/api/' + path, {
    method,
    headers: {
      ...(token ? { Authorization: 'Bearer ' + token } : {}),
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    body: JSON.stringify(body),
    cache: 'no-store',
    redirect: 'error',
  })
  if (!r.ok) throw Error((await r.json()).detail || 'Monitor unavailable')
  return r.json()
}

function Topology({ graph, m }: { graph: Graph; m?: Monitor }) {
  const [focus, setFocus] = useState<number>()
  const selected =
    graph.nodes.find((n) => n.id === (focus ?? m?.target.node)) ??
    graph.nodes[0]
  const last = m?.samples.at(-1)
  const name = (id: number) => graph.nodes.find((n) => n.id === id)?.name
  return (
    <section>
      <h2>Database topology</h2>
      <p>
        Visible objects · Lines show declared foreign keys, not observed
        traffic.
      </p>
      <div className="nodes">
        {graph.nodes.map((n) => (
          <button
            type="button"
            key={n.id}
            onClick={() => setFocus(n.id)}
            aria-pressed={selected === n}
            className={
              m?.target.node === n.id && m.reports.some((r) => !r.recovered)
                ? 'incident'
                : ''
            }
          >
            <Database size={18} /> {n.schema}.{n.name}
            <small>
              {n.kind === 'v'
                ? 'View · metadata only'
                : n.columns.length + ' visible columns'}
            </small>
            {m?.target.node === n.id && (
              <strong>
                {m.paused ? 'Paused' : m.overdue ? 'Worker overdue' : m.status}{' '}
                · last lag{' '}
                {last?.age == null ? '—' : Math.round(last.age) + 's'}
              </strong>
            )}
          </button>
        ))}
      </div>
      {graph.edges.map(([a, b], i) => (
        <div className="edge" key={i}>
          <button type="button" onClick={() => setFocus(a)}>
            {name(a)}
          </button>{' '}
          ── references ──{' '}
          <button type="button" onClick={() => setFocus(b)}>
            {name(b)}
          </button>
        </div>
      ))}
      {selected ? (
        <details key={selected.id} open>
          <summary>{selected.name} · columns</summary>
          {selected.columns.map((c) => (
            <p key={c.id}>
              {c.name} · {c.type} {c.primary ? ' · primary key' : ''}
              {c.indexed ? ' · indexed freshness candidate' : ''}
            </p>
          ))}
        </details>
      ) : (
        <p>
          No accessible objects in public or relay_lab. Check the observer
          grants.
        </p>
      )}
    </section>
  )
}

function Steps({ checks }: { checks: Check[] }) {
  return (
    <div className="nodes">
      {checks.map(([title, purpose, result], i) => (
        <article key={title}>
          <strong>
            {i + 1} · {title}
          </strong>
          <small>{purpose}</small>
          {result}
        </article>
      ))}
    </div>
  )
}

export default function ConnectDatabase() {
  const [mode, setMode] = useState(location.search === '?demo' ? 'demo' : ''),
    [token, setToken] = useState(''),
    [email, setEmail] = useState('')
  const [m, setM] = useState<Monitor>(),
    [p, setP] = useState<Preview>(),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false)
  const demo = mode === 'demo'
  const path = demo ? 'demo' : 'connections'
  useEffect(() => {
    if (!demo && !token) return
    let active = true
    const update = async () => {
      try {
        const rows = await request(path, token)
        if (active) {
          setM(rows[0])
          setError(demo && !rows.length ? 'Live demo is not configured.' : '')
        }
      } catch {
        if (active)
          setError(
            'Updates interrupted. Check the service or sign in again. Showing last known readings.',
          )
      }
    }
    void update()
    const timer = setInterval(update, 5000)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [path, token, demo])
  async function run(job: () => Promise<void>) {
    setBusy(true)
    setError('')
    try {
      await job()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to connect')
    } finally {
      setBusy(false)
    }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = Object.fromEntries(new FormData(form)) as Record<
      string,
      string
    >
    form.reset()
    void run(async () => {
      if (!token) {
        const r = await fetch(auth + '/auth/v1/' + (email ? 'verify' : 'otp'), {
          method: 'POST',
          headers: { apikey: key, 'Content-Type': 'application/json' },
          body: JSON.stringify(
            email
              ? { email, token: fields.code, type: 'email' }
              : { email: fields.email, create_user: true },
          ),
          redirect: 'error',
        })
        if (!r.ok) throw Error('Check your email or code and try again.')
        if (email) setToken((await r.json()).access_token)
        else setEmail(fields.email)
      } else if (!p) setP(await request('connections/preview', token, fields))
      else {
        setM(
          (
            await request(path, token, {
              preview: p.preview,
              target: fields.target,
              seconds: Number(fields.seconds),
              persistent: !!fields.persist,
            })
          )[0],
        )
        setP(undefined)
      }
    })
  }
  function act(action: string, body = {}) {
    void run(async () => {
      const base = 'connections/' + m!.id
      setM(
        (
          await (action === 'forget'
            ? request(base, token, undefined, 'DELETE')
            : request(base + '/' + action, token, body))
        )[0],
      )
    })
  }
  if (demo && m)
    return (
      <Suspense fallback={<main role="status">Loading shipment dashboard…</main>}>
        <DemoDashboard m={m} error={error} />
      </Suspense>
    )
  return (
    <main className="connect">
      <div className="mast">
        <img width="34" src="/relay.svg" alt="" /> Relay{' '}
        <span>Database monitoring</span>
        {mode && (
          <button disabled={busy} onClick={() => location.assign('/')}>
            {token ? 'Leave session' : 'Back'}
          </button>
        )}
      </div>
      {!mode ? (
        <section className="welcome">
          <small>RELAY / LIVE INVESTIGATIONS</small>
          <h1>Is your data arriving on time?</h1>
          <p>
            Follow a shipment pipeline or monitor the freshness of your own
            database.
          </p>
          <button
            className="go"
            onClick={() => {
              location.search = '?demo'
            }}
          >
            <Activity /> Try live demo
          </button>
          <button onClick={() => setMode('connect')}>
            <Database /> Connect my database <ArrowRight />
          </button>
          {['localhost', '127.0.0.1'].includes(location.hostname) && (
            <a href="?simulator">Open nine-class simulator</a>
          )}
        </section>
      ) : (
        <>
          {error && <p role="alert">{error}</p>}
          {demo && !m && !error && <p>Reading the latest shipment sample…</p>}
          {!demo && !m && (
            <section>
              <h2>{token ? 'Connect Supabase' : 'Sign in with Supabase'}</h2>
              {!auth || !key ? (
                <p>
                  Personal connections are disabled until Supabase Auth is
                  configured.
                </p>
              ) : (
                <form onSubmit={submit}>
                  {!token ? (
                    <>
                      {email ? (
                        <label>
                          Code sent to {email}
                          <input
                            required
                            name="code"
                            autoComplete="one-time-code"
                          />
                        </label>
                      ) : (
                        <label>
                          Email
                          <input required type="email" name="email" />
                        </label>
                      )}
                      <button className="go" disabled={busy}>
                        {email ? 'Verify code' : 'Email me a code'}
                      </button>
                    </>
                  ) : !p ? (
                    <>
                      <p>
                        Open Connect → Session pooler in Supabase. Use
                        relay_observer.PROJECT_REF on port 5432 or
                        relay_observer for direct connections. Use a dedicated
                        read-only login. Never paste an owner password or API
                        key.
                      </p>
                      <label>
                        PostgreSQL URI
                        <input
                          type="password"
                          name="uri"
                          required
                          autoComplete="off"
                          placeholder="postgresql://relay_observer.…"
                        />
                      </label>
                      <label>
                        Observer password, if omitted from URI
                        <input
                          type="password"
                          name="password"
                          autoComplete="new-password"
                        />
                      </label>
                      <button disabled={busy} className="go">
                        <ShieldCheck /> Test &amp; preview
                      </button>
                    </>
                  ) : (
                    <>
                      <Topology graph={p.graph} />
                      {p.targets.length ? (
                        <>
                          <label>
                            Indexed timestamp · publication fields preferred
                            <select name="target">
                              {p.targets.map((t) => (
                                <option key={t.id} value={t.id}>
                                  {t.label}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label>
                            Maximum age in seconds · suggested default, adjust
                            to your schedule
                            <input
                              required
                              type="number"
                              name="seconds"
                              min="10"
                              max="604800"
                              defaultValue="300"
                            />
                          </label>
                          <label>
                            <input type="checkbox" name="persist" /> Keep
                            monitoring until disconnected. Otherwise expires
                            after 15 minutes.
                          </label>
                          <p>
                            One encrypted credential per account. Checks run
                            every 30 seconds with the browser closed. Only the
                            latest timestamp is sampled.
                          </p>
                          <button disabled={busy} className="go">
                            Start monitoring
                          </button>
                        </>
                      ) : (
                        <p>
                          No indexed timestamptz field on an ordinary table.
                          Check grants or add an index.
                        </p>
                      )}
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          void run(async () => {
                            await request(
                              'connections/' + p.preview,
                              token,
                              undefined,
                              'DELETE',
                            )
                            setP(undefined)
                          })
                        }
                      >
                        Discard preview
                      </button>
                    </>
                  )}
                </form>
              )}
            </section>
          )}
          {m && (
            <>
              <section>
                <small>
                  {demo
                    ? 'LIVE DEMO · SYNTHETIC SHIPMENTS'
                    : 'SUPABASE · READ ONLY'}{' '}
                  · {m.seconds}s target
                </small>
                <h1>
                  {m.paused
                    ? 'Paused · ' + m.status
                    : m.overdue
                      ? 'Monitoring overdue'
                      : m.status}
                </h1>
                <p>
                  {m.target.label} · Last attempt {date(m.attempt)}
                </p>
                {m.status === 'No visible data' && (
                  <p>
                    Check row-level security, empty tables or null timestamps.
                  </p>
                )}
                {!demo && (
                  <>
                    <p>
                      {m.expires
                        ? 'Expires ' + date(m.expires)
                        : 'Continuous monitoring'}
                    </p>
                    <button
                      disabled={busy}
                      onClick={() => act(m.paused ? 'resume' : 'pause')}
                    >
                      {m.paused ? 'Resume' : 'Pause'}
                    </button>
                    <button
                      disabled={busy}
                      onClick={() => {
                        if (
                          confirm(
                            'Delete this monitor, credential and all its reports? Revoke the database login separately.',
                          )
                        )
                          act('forget')
                      }}
                    >
                      Disconnect &amp; forget
                    </button>
                  </>
                )}
              </section>
              <Topology graph={m.graph} m={m} />
              <section>
                <h2>Recent reads</h2>
                {m.samples
                  .slice(-5)
                  .reverse()
                  .map((s) => (
                    <p key={s.at}>
                      {date(s.at)} · latest output {date(s.latest)} ·{' '}
                      {s.age == null
                        ? 'No timestamp'
                        : s.age.toFixed(1) + 's old'}
                    </p>
                  ))}
                <h2>Latest checks</h2>
                <Steps checks={m.checks ?? []} />
              </section>
              <section>
                <h2>Investigations · {m.reports.length}</h2>
                {!m.reports.length && (
                  <p>Waiting for two consecutive late readings.</p>
                )}
                {m.reports.map((r) => (
                  <details key={r.id} open={!r.recovered}>
                    <summary>
                      {date(r.opened)} ·{' '}
                      {r.recovered ? 'Recovered ' + date(r.recovered) : 'Open'}{' '}
                      · {r.review}
                    </summary>
                    <Steps checks={r.checks} />
                    <h3>Root cause · {r.cause}</h3>
                    <p>{r.action}</p>
                    {!demo &&
                      ['Approved', 'Rejected'].map((decision) => (
                        <button
                          key={decision}
                          disabled={busy}
                          onClick={() =>
                            act('review', { decision, report: r.id })
                          }
                        >
                          {decision === 'Approved'
                            ? 'Approve recommendation'
                            : 'Reject'}
                        </button>
                      ))}
                    <a
                      download={'relay-' + r.id + '.json'}
                      href={
                        'data:application/json;charset=utf-8,' +
                        encodeURIComponent(JSON.stringify(r, null, 2))
                      }
                    >
                      Export report
                    </a>
                  </details>
                ))}
              </section>
            </>
          )}
        </>
      )}
    </main>
  )
}
