import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { Action } from '~/components/action'
import { Cell, Table } from '~/components/table'
import { Time } from '~/components/time'
import { get, getMe, type Schemas } from '~/lib/api'
import { words } from '~/lib/text'

export const metadata = { title: 'Staff' }

const ROLES: [string, string][] = [
  ['SUPPORT', 'Support: customers and their work; stop it or have it tried again'],
  ['BILLING', 'Billing: customers, their plans and limits'],
  ['ENGINEER', 'Engineer: like support, and the switches'],
  ['SUPERADMIN', 'Superadmin: everything, needs a second person']
]

export default async function StaffPage() {
  const [found, me] = await Promise.all([get<Schemas['StaffRead'][]>('/staff'), getMe()])
  if (!found.ok) return <ErrorState failure={found} />
  return (
    <>
      <PageHeader
        title="Staff"
        description="Who may sign in here. They also have to be members of our GitHub organization with two-factor authentication."
        actions={
          <Action
            label="Add somebody"
            title="Add somebody to the staff"
            explain="They can sign in with this GitHub account at once."
            path="/staff"
            tone="default"
            fields={
              <>
                <div className="grid gap-1.5">
                  <Label htmlFor="login">GitHub login</Label>
                  <Input id="login" name="login" required maxLength={39} autoComplete="off" />
                </div>
                <RoleSelect role="SUPPORT" />
              </>
            }
          />
        }
      />
      <Table label="Staff" head={['Person', 'Role', 'Added by', 'Signed in', '']} empty="Nobody is on the list.">
        {found.data.map((person) => (
          <tr key={person.id}>
            <Cell>
              <span className="font-medium">{person.login}</span>
              {person.name ? <div className="text-xs text-muted-foreground">{person.name}</div> : null}
            </Cell>
            <Cell>{words(person.role)}</Cell>
            <Cell>{person.added_by ?? 'On the server'}</Cell>
            <Cell>
              <Time at={person.signed_in_at} />
            </Cell>
            <Cell>
              {me.ok && me.data.id === person.id ? null : (
                <div className="flex justify-end gap-2">
                  <Action
                    label="Change role"
                    title={`Another role for ${person.login}`}
                    explain="They have to sign in again."
                    path={`/staff/${person.id}/role`}
                    fields={<RoleSelect role={person.role} />}
                  />
                  <Action
                    label="Remove"
                    title={`Remove ${person.login}`}
                    explain="Their session ends at once. What they did stays in the log."
                    path={`/staff/${person.id}/remove`}
                    tone="destructive"
                  />
                </div>
              )}
            </Cell>
          </tr>
        ))}
      </Table>
    </>
  )
}

function RoleSelect({ role }: { role: string }) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor="role">Role</Label>
      <Select id="role" name="role" defaultValue={role}>
        {ROLES.map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </Select>
    </div>
  )
}
