import 'server-only'

import { ClientSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'

/** Names for the clients that these things belong to. Most teams have none, and then nobody asks. */
export async function clientNames(teamId: string, things: { client_id: string | null }[]): Promise<Map<string, string>> {
  if (!things.some((thing) => thing.client_id)) return new Map()
  const clients = await apiGet(`/teams/${teamId}/clients`, ClientSchema.array())
  return new Map(clients.ok ? clients.data.map((client) => [client.id, client.name]) : [])
}
