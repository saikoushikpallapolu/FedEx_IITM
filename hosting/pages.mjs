// The build appends the static app as FILES, never the gateway credentials.
export default {
  async fetch(req, env) {
    const url = new URL(req.url)
    const path = url.pathname
    if (!path.startsWith('/api/')) {
      const file = FILES[path === '/' ? '/index.html' : path]
      if (!Array.isArray(file)) return new Response('Not found',{status:404})
      return new Response(file[1],{headers:{
        'Content-Type':file[0], 'X-Content-Type-Options':'nosniff',
        'Cache-Control':path.startsWith('/assets/')?'public,max-age=86400,immutable':'no-cache',
        'Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
        'Referrer-Policy':'no-referrer'
      }})
    }
    const action = req.method === 'GET' && path === '/api/demo' ? 'read' :
      req.method === 'POST' && req.headers.get('origin')===url.origin &&
      req.headers.get('X-Relay-Demo')==='sandbox' && path.match(/^\/api\/demo\/feed\/(stall|resume)$/)?.[1]
    if(!action || !env.PROOF || !env.PUBLISHABLE) return new Response('{}',{status:403})
    const sid = req.headers.get('Cookie')?.match(/(?:^|;\s*)__Host-relay=([a-f0-9-]{36})(?:;|$)/)?.[1]
    if(!sid && action!=='read') return new Response('{}',{status:409})
    const visitor = sid || crypto.randomUUID()
    let stage='fetch'
    try {
    const r = await fetch('https://myqfysqdrfdykhsysmna.supabase.co/rest/v1/rpc/relay_session',{
      method:'POST',headers:{apikey:env.PUBLISHABLE,'content-type':'application/json'},
      body:JSON.stringify({visitor,operation:action,proof:env.PROOF}),redirect:'manual'
    })
    if(!r.ok) return Response.json({detail:'Demo unavailable. Try again shortly.'},{status:503})
    stage='read'
    const data = await r.text()
    stage='reply'
    return new Response(data,{headers:{'Content-Type':'application/json','Cache-Control':'private,no-store',
      'Set-Cookie':'__Host-relay='+visitor+'; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=1200'}})
    } catch { return new Response(JSON.stringify({detail:'Service unavailable',stage}),{status:502}) }
  }
}
