import type { EnvironmentSettings } from '@/lib/api/schemas'

/** The settings of an environment as people call them; also for what the API calls `pending_settings`. */
const NAMES: Record<string, string> = {
  cpu: 'processor',
  memory: 'memory',
  min_tasks: 'copies that always run',
  max_tasks: 'most copies under load',
  services: 'sizes of services',
  log_days: 'how long logs are kept',
  monthly_budget_usd: 'budget',
  access: 'who can open it',
  allowed_cidrs: 'allowed addresses',
  egress_ports: 'outgoing ports',
  database: 'database',
  cache: 'cache',
  alerts: 'alerts',
  grows: 'more copies under load',
  other_servers: 'servers'
}

export function settingName(key: string): string {
  const [first = key] = key.split('.')
  return NAMES[first] ?? key.replaceAll(/[._]/g, ' ')
}

/** Names of what differs, each once. */
export function changedNames(before: EnvironmentSettings, after: Partial<EnvironmentSettings>): string[] {
  const keys = Object.keys(after) as (keyof EnvironmentSettings)[]
  const differ = keys.filter((key) => JSON.stringify(before[key]) !== JSON.stringify(after[key]))
  return [...new Set(differ.map(settingName))]
}
