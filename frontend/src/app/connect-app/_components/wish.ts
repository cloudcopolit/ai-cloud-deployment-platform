const NAMES = [
  'response_type',
  'client_id',
  'redirect_uri',
  'code_challenge',
  'code_challenge_method',
  'scope',
  'state',
  'resource'
] as const
export type AskedFor = Record<(typeof NAMES)[number], string>

/** What the app wrote into the address. Null: this page was opened without one. */
export function readWish(search: string): AskedFor | null {
  const given = new URLSearchParams(search)
  if (!given.get('client_id')) return null
  return Object.fromEntries(NAMES.map((name) => [name, given.get(name) ?? ''])) as AskedFor
}
