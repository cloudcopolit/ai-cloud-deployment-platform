import { ROLES, type Role } from '@/lib/api/schemas'
import type { Plain } from '@/lib/text/say'

/** Names the API uses (backend/app/core/permissions.py). */
export type Permission =
  | 'view'
  | 'team'
  | 'details'
  | 'develop'
  | 'deploy'
  | 'approve'
  | 'variables'
  | 'environments'
  | 'connections'
  | 'members'
  | 'audit'
  | 'billing'
  | 'own'

/** Hides what the API would refuse. The API decides; this only saves a click that fails. */
export function may(subject: { permissions: string[] | null }, permission: Permission): boolean {
  return subject.permissions?.includes(permission) ?? false
}

/** For somebody who was invited to one client; the others are about the whole team. */
export const CLIENT_ROLES: readonly Role[] = ['DEVELOPER', 'APPROVER', 'VIEWER']

/** Roles that cannot be given here: about a whole team to somebody of one client, or an owner by
 *  somebody who is none. */
export function rolesNotFor(oneClient: boolean, owns: boolean): Role[] {
  if (oneClient) return ROLES.filter((role) => !CLIENT_ROLES.includes(role))
  return owns ? [] : ['OWNER']
}

export const ROLE_TEXT: Record<Role, { label: Plain; text: Plain }> = {
  OWNER: { label: 'Owner', text: 'Everything, including other owners and invoices.' },
  ADMIN: { label: 'Admin', text: 'Environments, connections, members and approvals.' },
  DEVELOPER: { label: 'Developer', text: 'Analyzes code, designs, plans deployments and sets variables. Does not approve.' },
  APPROVER: { label: 'Approver', text: 'Sees everything and approves plans. Changes nothing else.' },
  BILLING: { label: 'Billing', text: 'Sees projects and prices, and the invoices.' },
  VIEWER: { label: 'Viewer', text: 'Only looks.' }
}
