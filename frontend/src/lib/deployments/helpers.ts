import type { ApiFailure } from '@/lib/api/result'
import type { DeploymentSummary, Environment, Variables } from '@/lib/api/schemas'

export function shortId(id: string): string {
  return id.slice(0, 8)
}

export function shortDigest(imageUri: string | null | undefined): string {
  if (!imageUri) return '—'
  const digest = imageUri.split('@')[1]
  return digest ? `${digest.slice(0, 19)}…` : imageUri
}

const FAILED = new Set(['FAILED', 'TIMED_OUT', 'BLOCKED', 'DESTROY_FAILED'])

/** `filter` is "all", "failed" or the id of an environment. */
export function filterDeployments(deployments: DeploymentSummary[], filter: string): DeploymentSummary[] {
  if (filter === 'all') return deployments
  if (filter === 'failed') return deployments.filter((d) => FAILED.has(d.status))
  return deployments.filter((d) => d.environment.id === filter)
}

/** Successful releases of an environment that can come back, newest first, without the live one. */
export function rollbackCandidates(
  deployments: DeploymentSummary[],
  environment: Pick<Environment, 'id' | 'live_deployment_id'>
): DeploymentSummary[] {
  const own = deployments
    .filter((d) => d.environment.id === environment.id)
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
  const destroyed = own.findIndex((d) => d.status === 'DESTROYED')
  const sinceDestroyed = destroyed === -1 ? own : own.slice(0, destroyed)
  return sinceDestroyed.filter((d) => d.status === 'SUCCESS' && d.id !== environment.live_deployment_id)
}

export function hasReason(failure: ApiFailure | null, code: string): boolean {
  return Boolean(failure?.details?.some((d) => d.code === code))
}

/** "203.0.113.7, 198.51.100.0/24" → ranges; a single address becomes /32. */
export function parseCidrs(text: string): string[] {
  return text
    .split(/[\s,]+/)
    .map((part) => part.trim())
    .filter(Boolean)
    .map((part) => (part.includes('/') ? part : `${part}/32`))
}

export type ParsedVariable = { name: string; value: string; secret: boolean }

const SECRET_NAME = /(SECRET|PASSWORD|PASSWD|TOKEN|PRIVATE|CREDENTIAL|API_?KEY|_KEY$|_DSN$|DATABASE_URL|REDIS_URL|MONGO.*URI)/i
const PUBLIC_NAME = /^(NEXT_PUBLIC_|VITE_|REACT_APP_|NUXT_PUBLIC_|PUBLIC_|EXPO_PUBLIC_)/

/** Whether a variable should start as a secret; the person can always change it. */
export function looksSecret(name: string): boolean {
  return !PUBLIC_NAME.test(name) && SECRET_NAME.test(name)
}

export type NewValue = { name: string; kind: 'plain' | 'secret'; value?: string; generate?: boolean }

/** What CloudPilot can fill in by itself for the names that have no value yet. */
export function knownValues({ missing, suggested }: Pick<Variables, 'missing' | 'suggested'>): NewValue[] {
  return missing.flatMap((name): NewValue[] => {
    const suggestion = suggested[name]
    if (!suggestion) return []
    const { kind, value } = suggestion
    return [value === null ? { name, kind, generate: true } : { name, kind, value }]
  })
}

/** Reads a pasted .env file. Nothing leaves the browser until the person saves. */
export function parseDotEnv(text: string): ParsedVariable[] {
  const found = new Map<string, ParsedVariable>()
  for (const raw of text.split('\n')) {
    const line = raw.trim().replace(/^export\s+/, '')
    const match = /^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/.exec(line)
    if (!match) continue
    const [, name, rest] = match
    const quoted = /^(["'])(.*)\1\s*(?:#.*)?$/.exec(rest)
    const value = quoted ? quoted[2] : rest.replace(/\s+#.*$/, '').trim()
    found.set(name, { name, value, secret: looksSecret(name) })
  }
  return [...found.values()]
}
