// The live site, a free Cloudflare Pages project (deploy.sh). It keeps every finished answer.
// Only a question that is new goes on to Django, which sleeps on its free host when nobody asks.
const WEEK = 7 * 24 * 60 * 60

/** One name for one question: the defaults filled in, the order fixed. The page is the same for all. */
function nameOf(url) {
  if (url.pathname !== '/api/route/') return url.pathname
  const { start = '', finish = '', start_gallons = 50, stop_cost = 5 } = Object.fromEntries(url.searchParams)
  return JSON.stringify([start.trim(), finish.trim(), Number(start_gallons), Number(stop_cost)]).slice(0, 400)
}

function send(body, type, cache) {
  const headers = { 'Content-Type': type, 'X-Cache': cache, 'Referrer-Policy': 'strict-origin-when-cross-origin' }
  return new Response(body, { headers: { ...headers, 'X-Content-Type-Options': 'nosniff' } })
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url)
    if (request.method !== 'GET' || !['/', '/api/route/'].includes(url.pathname)) {
      return env.ASSETS.fetch(request) // the video and the pictures of the README
    }
    const name = nameOf(url)
    const kept = await env.ANSWERS.getWithMetadata(name, { type: 'stream', cacheTtl: 3600 })
    if (kept.value) return send(kept.value, kept.metadata.type, 'HIT')

    const reply = await fetch(env.API + url.pathname + url.search)
    // The app says what may be kept: no errors, and no answer that says it made a routing call.
    if (!reply.ok || !reply.headers.get('Cache-Control')?.includes('s-maxage')) return reply
    const body = await reply.arrayBuffer()
    const type = reply.headers.get('Content-Type')
    const keep = env.ANSWERS.put(name, body, { expirationTtl: WEEK, metadata: { type } })
    ctx.waitUntil(keep.catch(() => {})) // 1,000 a day are free; without it the answer is still right
    return send(body, type, 'MISS')
  },
}
