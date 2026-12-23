/* eslint-disable @next/next/no-location-assign-relative-destination */
/** A change, from the browser. Returns what went wrong in words, or what came back. */
export async function act<T = null>(
  method: 'POST' | 'PUT',
  path: string,
  body: Record<string, unknown> = {}
): Promise<{ ok: true; data: T } | { ok: false; message: string }> {
  let answer: Response
  try {
    answer = await fetch(`/api${path}`, {
      method,
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(body)
    })
  } catch {
    return { ok: false, message: 'The console cannot be reached.' }
  }
  if (answer.status === 401) window.location.assign('/login')
  const data = answer.status === 204 ? null : await answer.json().catch(() => null)
  if (answer.ok) return { ok: true, data: data as T }
  return { ok: false, message: data?.error?.message ?? `That did not work (${answer.status}).` }
}
