import type { Role } from '@/lib/api/schemas'
import type { Plain } from '@/lib/text/say'

/** Names the API uses (backend/app/core/permissions.py). */
export type Permission =
  | 'view'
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

export const ROLE_TEXT: Record<Role, { label: Plain; text: Plain }> = {
  OWNER: { label: 'Owner', text: 'Everything, including other owners and invoices.' },
  ADMIN: { label: 'Admin', text: 'Environments, connections, members and approvals.' },
  DEVELOPER: { label: 'Developer', text: 'Analyzes code, designs, plans deployments and sets variables. Does not approve.' },
  APPROVER: { label: 'Approver', text: 'Sees everything and approves plans. Changes nothing else.' },
  BILLING: { label: 'Billing', text: 'Sees projects and prices, and the invoices.' },
  VIEWER: { label: 'Viewer', text: 'Only looks.' }
}
