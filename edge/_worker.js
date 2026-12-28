// The live site, a free Cloudflare Pages project (deploy.sh). It keeps every finished answer for a
// week: in the data centre next to the visitor, and in one store (KV) for all data centres.
// Only a question that is new goes on to Django, which sleeps on its free host when nobody asks.
const WEEK = 7 * 24 * 60 * 60
const VERSION = 'v4' // raise it when the page or the answers change: the kept ones are then forgotten

/** One name for one question: defaults filled in, order fixed. The page is the same for all trips. */
function nameOf(url) {
  if (url.pathname === '/') return '/'
  const { start = '', finish = '', start_gallons = 50, stop_cost = 5, reserve_miles = 0 } = Object.fromEntries(url.searchParams)
  return JSON.stringify([start.trim(), finish.trim(), Number(start_gallons), Number(stop_cost), Number(reserve_miles)]).slice(0, 400)
}

/** `body` is compressed already, so that Cloudflare does not do it again for each visitor. */
function answer(body, type, from) {
  return new Response(body, {
    encodeBody: 'manual',
    headers: {
      'Content-Type': type,
      'Content-Encoding': 'gzip',
      'Cache-Control': 'public, max-age=300, s-maxage=' + WEEK,
      'Referrer-Policy': 'strict-origin-when-cross-origin',
      'X-Content-Type-Options': 'nosniff',
      'X-Cache': from,
    },
  })
}

/** Safari plays a video only in parts, and Pages sends files only as a whole. So it is cut here. */
async function video(request, env) {
  const file = await env.ASSETS.fetch(request.url)
  const [, first, last] = /^bytes=(\d*)-(\d*)$/.exec(request.headers.get('Range') ?? '') ?? []
  if (!file.ok || !(first || last)) return file
  const bytes = await file.arrayBuffer()
  const size = bytes.byteLength
  const from = first ? Number(first) : Math.max(size - Number(last), 0)
  const to = first && last ? Math.min(Number(last), size - 1) : size - 1
  if (from > to) return new Response(null, { status: 416, headers: { 'Content-Range': `bytes */${size}` } })
  return new Response(bytes.slice(from, to + 1), {
    status: 206,
    headers: { 'Content-Type': 'video/mp4', 'Content-Range': `bytes ${from}-${to}/${size}`, 'Accept-Ranges': 'bytes' },
  })
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url)
    if (url.pathname === '/demo.mp4' && request.method === 'GET') return video(request, env)
    if (!['GET', 'HEAD'].includes(request.method) || !['/', '/api/route/'].includes(url.pathname)) {
      return env.ASSETS.fetch(request) // the video and the pictures of the README
    }
    const name = VERSION + nameOf(url)
    const near = new Request(url.origin + '/kept/' + encodeURIComponent(name))
    const hit = await caches.default.match(near)
    if (hit) return hit

    const kept = await env.ANSWERS.getWithMetadata(name, 'arrayBuffer')
    if (kept.value) {
      ctx.waitUntil(caches.default.put(near, answer(kept.value, kept.metadata.type, 'HIT')))
      return answer(kept.value, kept.metadata.type, 'HIT')
    }

    const reply = await fetch(env.API + url.pathname + url.search)
    // The app says what may be kept: no errors, and no answer that says it made a routing call.
    if (!reply.ok || !reply.headers.get('Cache-Control')?.includes('s-maxage')) return reply
    const type = reply.headers.get('Content-Type')
    const body = await new Response(reply.body.pipeThrough(new CompressionStream('gzip'))).arrayBuffer()
    ctx.waitUntil(caches.default.put(near, answer(body, type, 'HIT')))
    // 1,000 writes a day are free. One that is refused changes nothing for the visitor.
    ctx.waitUntil(env.ANSWERS.put(name, body, { expirationTtl: WEEK, metadata: { type } }).catch(() => {}))
    return answer(body, type, 'MISS')
  },
}
