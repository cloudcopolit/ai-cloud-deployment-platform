import type { AwsAccount, Environment, Server } from '@/lib/api/schemas'

/** Where an environment can run: the team's verified AWS accounts and its connected servers. */
export type Places = { accounts: AwsAccount[]; servers: Server[] }

/** One value for a select: "aws:<id>", "server:<id>" or nothing yet. */
export function placeOf(environment: Pick<Environment, 'aws_account_id' | 'server_id'>): string {
  if (environment.server_id) return `server:${environment.server_id}`
  return environment.aws_account_id ? `aws:${environment.aws_account_id}` : ''
}

export function placeFields(value: string): { aws_account_id?: string; server_id?: string } {
  const [kind, id] = value.split(':')
  if (!id) return {}
  return kind === 'server' ? { server_id: id } : { aws_account_id: id }
}

export const firstPlace = ({ accounts, servers }: Places): string =>
  accounts[0] ? `aws:${accounts[0].id}` : servers[0] ? `server:${servers[0].id}` : ''

export const isServer = (value: string): boolean => value.startsWith('server:')
