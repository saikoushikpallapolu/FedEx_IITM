// The build appends the static app as FILES, never the gateway credentials.
export default {
  async fetch(req, env) {
    const url = new URL(req.url)
    const path = url.pathname
    const session = req.headers.get('Cookie')?.match(/(?:^|;\s*)__Host-investigation=([a-f0-9]{32})(?:;|$)/)?.[1]
    if (!path.startsWith('/api/')) {
      const file = FILES[path === '/' ? '/index.html' : path]
      if (!Array.isArray(file)) return new Response('Not found',{status:404})
      return new Response(file[1],{headers:{
        ...(file[0].startsWith('text/html') ? {'Set-Cookie':'__Host-investigation='+(session || crypto.randomUUID().replaceAll('-',''))+'; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=86400'} : {}),
        'Content-Type':file[0], 'X-Content-Type-Options':'nosniff',
        'Cache-Control':path.startsWith('/assets/')?'public,max-age=86400,immutable':'no-cache',
        'Content-Security-Policy':"default-src 'self'; connect-src 'self' https://cnluzxamumzgaasonaac.supabase.co; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
        'Referrer-Policy':'no-referrer'
      }})
    }
    if (!path.startsWith('/api/demo')) {
      const personal = /^\/api\/connections(?:\/preview|\/[a-f0-9]{32}(?:\/(?:pause|resume|review))?)?$/.test(path)
      const simulator = /^\/api\/(?:config|line(?:\/inject|\/restore)?|simulate|analytics|investigate|runs(?:\/INC-[A-F0-9]{10}(?:\/review)?)?)$/.test(path)
      if (!env.GATEWAY || (!personal && !simulator) ||
          !['GET','POST','DELETE'].includes(req.method) ||
          (req.method !== 'GET' && req.headers.get('origin') !== url.origin)) return new Response('{}',{status:403})
      if (!session) return Response.json({detail:'Reload Relay to start a session.'},{status:401})
      const headers = {'X-Relay-Gateway':env.GATEWAY,'X-Relay-Visitor':session,'Content-Type':'application/json'}
      if (personal) headers.Authorization = req.headers.get('Authorization') || ''
      const size = Number(req.headers.get('content-length'))
      if (req.method==='POST' && (!size || size > (personal ? 4096 : 256000) ||
          !req.headers.get('content-type')?.startsWith('application/json'))) return new Response('{}',{status:413})
      try {
        const upstream = await fetch('https://relay-shaastra-api.onrender.com'+path,{
          method:req.method,headers,redirect:'manual',body:req.method==='POST'?await req.arrayBuffer():undefined
        })
        if (upstream.headers.get('content-type')?.includes('application/json'))
          return new Response(upstream.body,{status:upstream.status,headers:{
            'Content-Type':'application/json','Cache-Control':'private,no-store','X-Content-Type-Options':'nosniff'
          }})
      } catch { /* Provider errors may contain internal details. */ }
      return Response.json({detail:'Relay is waking up. Retry in a minute.'},{status:503})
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
