import 'server-only'

import { AwsAccountSchema, ServerSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import type { Places } from './places'

/** What the team can deploy to now. */
export async function teamPlaces(teamId: string): Promise<Places> {
  const [accounts, servers] = await Promise.all([
    apiGet(`/teams/${teamId}/aws-accounts`, AwsAccountSchema.array()),
    apiGet(`/teams/${teamId}/servers`, ServerSchema.array())
  ])
  return {
    accounts: accounts.ok ? accounts.data.filter((a) => a.status === 'ACTIVE') : [],
    servers: servers.ok ? servers.data.filter((s) => s.status === 'ACTIVE') : []
  }
}
