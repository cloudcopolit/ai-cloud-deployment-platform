const API_URL = process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000'

/** Programs that connect look for these at the root of the address, where the site answers when the
 *  API lives under a path of it. The API writes them; the site passes them on. */
export async function fromTheApi(name: string): Promise<Response> {
  try {
    const answer = await fetch(`${API_URL}/.well-known/${name}`, { cache: 'no-store', signal: AbortSignal.timeout(5_000) })
    if (!answer.ok) return new Response(null, { status: 404 })
    return new Response(await answer.text(), {
      headers: { 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=3600' }
    })
  } catch {
    return new Response(null, { status: 503 })
  }
}
