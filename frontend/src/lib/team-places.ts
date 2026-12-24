import 'server-only'

import { AwsAccountSchema, ProjectSchema, ServerSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import type { Places } from './places'

/** What a project of the team can be deployed to now. A place of another client is not offered: the
 *  API would refuse it. */
export async function teamPlaces(teamId: string, clientId: string | null): Promise<Places> {
  const fits = (place: { client_id: string | null }) => place.client_id === null || place.client_id === clientId
  const [accounts, servers] = await Promise.all([
    apiGet(`/teams/${teamId}/aws-accounts`, AwsAccountSchema.array()),
    apiGet(`/teams/${teamId}/servers`, ServerSchema.array())
  ])
  return {
    accounts: accounts.ok ? accounts.data.filter((a) => a.status === 'ACTIVE' && fits(a)) : [],
    servers: servers.ok ? servers.data.filter((s) => s.status === 'ACTIVE' && fits(s)) : []
  }
}

/** Where the applications of this project's team run already, so that a design has the prices of there. */
export async function homeRegion(projectId: string): Promise<string> {
  const project = await apiGet(`/projects/${projectId}`, ProjectSchema)
  const places = project.ok ? await teamPlaces(project.data.team_id, project.data.client_id) : null
  return places?.accounts[0]?.default_region ?? 'us-east-1'
}
