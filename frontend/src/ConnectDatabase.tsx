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
const hosted = import.meta.env.VITE_RELAY_API === 'same-origin'
const api = hosted ? location.origin : import.meta.env.VITE_RELAY_API
const auth = import.meta.env.VITE_SUPABASE_URL
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY

const local =
  location.origin === 'http://127.0.0.1:5175' &&
  api === 'http://127.0.0.1:8095' &&
  !auth &&
  !key
const labUri = 'postgresql://relay_observer@127.0.0.1:55439/postgres'

function localSession() {
  const id = 'relay.local.workspace'
  const previous = localStorage.getItem(id)
  if (previous && /^[a-f0-9]{64}$/.test(previous)) return previous
  const value = Array.from(crypto.getRandomValues(new Uint8Array(32)), (n) =>
    n.toString(16).padStart(2, '0'),
  ).join('')
  localStorage.setItem(id, value)
  return value
}

async function request(
  path: string,
  token: string,
  body?: object,
  method = body ? 'POST' : 'GET',
) {
  const service = local && path !== 'demo' ? 'http://127.0.0.1:8096' : api
  const r = await fetch(service + '/api/' + path, {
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

function Topology({ graph }: { graph: Graph }) {
  const [focus, setFocus] = useState<number>()
  const selected = graph.nodes.find((n) => n.id === focus) ?? graph.nodes[0]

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
          >
            <Database size={18} /> {n.schema}.{n.name}
            <small>
              {n.kind === 'v'
                ? 'View · metadata only'
                : n.columns.length + ' visible columns'}
            </small>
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

export default function ConnectDatabase() {
  const mode =
    location.search === '?demo'
      ? 'demo'
      : location.search === '?connect'
        ? 'connect'
        : ''
  const [token, setToken] = useState(() =>
      local && mode === 'connect' ? localSession() : '',
    ),
    [loading, setLoading] = useState(mode === 'connect' && local),
    [email, setEmail] = useState('')
  const [m, setM] = useState<Monitor>(),
    [p, setP] = useState<Preview>(),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false)
  async function guestSession() {
    const refresh = localStorage.getItem('relay.guest')
    const response = await fetch(auth + '/auth/v1/' + (refresh ? 'token?grant_type=refresh_token' : 'signup'), {
      method: 'POST', headers: { apikey: key, 'Content-Type': 'application/json' },
      body: JSON.stringify(refresh ? { refresh_token: refresh } : { data: {} }),
      redirect: 'error',
    })
    if (!response.ok) {
      if (refresh && response.status === 400) localStorage.removeItem('relay.guest')
      throw Error('Guest session unavailable. Please retry in a moment.')
    }
    const session = await response.json()
    localStorage.setItem('relay.guest', session.refresh_token)
    setLoading(true)
    setToken(session.access_token)
  }
  const demo = mode === 'demo'
  const path = demo ? 'demo' : 'connections'
  useEffect(() => {
    if ((!demo && !token) || busy || p) return
    let active = true
    const update = async () => {
      try {
        const rows = await request(path, token)
        if (active) {
          setLoading(false)
          setM(rows[0])
          setError((old) =>
            demo && !rows.length
              ? 'Live demo is not configured.'
              : old.startsWith('Updates interrupted')
                ? ''
                : old,
          )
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
  }, [path, token, demo, busy, p])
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
        if (email) {
          setLoading(true)
          setToken((await r.json()).access_token)
        } else setEmail(fields.email)
      } else if (!p) {
        const preview: Preview = await request('connections/preview', token, fields)
        form.reset()
        setP(preview)
      } else {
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
  if (m)
    return (
      <Suspense fallback={<main role="status">Loading dashboard…</main>}>
        <DemoDashboard
          m={m}
          error={error}
          manage={demo ? undefined : act}
          busy={busy}
        />
      </Suspense>
    )
  return (
    <main className="connect">
      <div className="mast">
        <img width="34" src="/relay.svg" alt="" /> Relay{' '}
        <span>Database monitoring</span>
        {mode && (
          <button disabled={busy} onClick={() => location.assign('/')}>
            {token && !local ? 'Leave session' : 'Back'}
          </button>
        )}
      </div>
      {!mode ? (
        <section className="welcome">
          <small>RELAY / LIVE INVESTIGATIONS</small>
          <h1>Investigate a shipment delay</h1>
          <p>
             {hosted ? 'Inject a fault in Live flow or explore all nine failure classes in Snapshot lab. Follow the investigation map, inspect evidence and review the diagnosis.' : 'Follow a shipment pipeline or monitor the freshness of your own database.'}
          </p>
          {hosted && <button className="go" onClick={() => location.assign('/?simulator')}>
            <Activity /> Open investigation simulator
          </button>}
          <button
            className={hosted ? '' : 'go'}
            onClick={() => {
              location.search = '?demo'
            }}
          >
            <Activity /> {hosted ? 'Live Supabase shipment sandbox' : 'Try live demo'}
          </button>
          <button onClick={() => location.assign('/?connect')}>
            <Database /> Connect my database <ArrowRight />
          </button>
          {['localhost', '127.0.0.1'].includes(location.hostname) && (
            <a href="?simulator">Open nine-class simulator</a>
          )}
        </section>
      ) : (
        <>
          {error && <p role="alert">{error}</p>}
          {loading && !error && (
            <p role="status">Checking saved connections…</p>
          )}
          {demo && !m && !error && <p>Reading the latest shipment sample…</p>}
          {!demo && !loading && (
            <section>
              <h2>
                {token ? 'Connect your database' : 'Sign in with Supabase'}
              </h2>
              {!local && (!auth || !key) ? (
                <p>
                  Personal connections are disabled until Supabase Auth is
                  configured.
                </p>
              ) : (
                <form onSubmit={submit}>
                  {!token ? (
                    <>
                      {hosted && !email && <>
                        <button type="button" className="go" disabled={busy} onClick={() => void run(guestSession)}>
                          Continue as guest
                        </button>
                        <p>Guest access stays in this browser. Use a test database and disconnect before clearing browser data. Email codes are for authorized accounts.</p>
                      </>}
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
                        Connect a Supabase test project using its dedicated read-only
                        <code> relay_observer</code> login. If you just want to try Relay,
                        <a href="/?demo"> open the shipment sandbox</a> without database credentials.
                      </p>
                      <details>
                        <summary>Find and format the connection URL</summary>
                        <p>
                          In Supabase, open <strong>Connect → Session pooler</strong>.
                          Copy the host and project reference from the URI. Use port
                          5432 and replace the default database owner with
                          <code> relay_observer.PROJECT_REF</code>.
                        </p>
                        <p>
                          <code style={{ overflowWrap: 'anywhere' }}>
                            postgresql://relay_observer.PROJECT_REF@POOLER_HOST:5432/postgres
                          </code>
                        </p>
                        <p>
                          Enter the observer password separately below. If the URL
                          already includes it, leave the password field blank. For
                          a direct Supabase endpoint, use <code>relay_observer</code>
                          {' '}as the username. Keep owner passwords and API keys out
                          of this form.
                        </p>
                      </details>
                      {local && (
                        <p>
                          Local preview · Your browser profile owns this
                          monitor. Use a test database and restricted
                          credentials.
                        </p>
                      )}
                      <label>
                        PostgreSQL connection URL
                        <input
                          type="password"
                          name="uri"
                          required
                          autoComplete="off"
                          placeholder="postgresql://relay_observer.…"
                        />
                      </label>
                      <label>
                        Observer password, if omitted from URL
                        <input
                          type="password"
                          name="password"
                          autoComplete="new-password"
                        />
                      </label>
                      <button disabled={busy} className="go">
                        <ShieldCheck />{' '}
                        {busy ? 'Checking connection…' : 'Connect & preview'}
                      </button>
                      {local && (
                        <button
                          type="button"
                          onClick={(event) => {
                            const form = event.currentTarget.form!
                            form.reset()
                            ;(
                              form.elements.namedItem('uri') as HTMLInputElement
                            ).value = labUri
                            form.requestSubmit()
                          }}
                          disabled={busy}
                        >
                          Try the local sample database
                        </button>
                      )}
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
                              defaultValue={
                                local &&
                                p.targets[0]?.label ===
                                  'relay_lab.tracking_updates.published_at'
                                  ? 20
                                  : 300
                              }
                            />
                          </label>
                          <label>
                            <input type="checkbox" name="persist" /> Keep
                            monitoring until disconnected. Otherwise expires
                            after 15 minutes.
                          </label>
                          <p>
                            One encrypted credential per{' '}
                            {local
                              ? 'browser profile on this computer'
                              : 'account'}
                            . {hosted ? 'Checks run every 30 seconds while the free server is awake. Monitoring can pause after 15 minutes without traffic.' : 'Checks run every 30 seconds with the browser closed.'} Only the latest timestamp is sampled.
                          </p>
                          <button disabled={busy} className="go">
                            {busy ? 'Starting…' : 'Start live investigation'}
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
        </>
      )}
    </main>
  )
}
