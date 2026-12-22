import { Select } from '@/components/ui/select'
import { ROLES, type Role } from '@/lib/api/schemas'
import { ROLE_TEXT } from '@/lib/permissions'

export function RoleSelect({
  id,
  label,
  value,
  without = [],
  disabled = false,
  onChange
}: {
  id?: string
  label?: string
  value: Role
  /** roles this person may not give */
  without?: Role[]
  disabled?: boolean
  onChange: (role: Role) => void
}) {
  return (
    <Select
      id={id}
      aria-label={label}
      value={value}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value as Role)}
    >
      {ROLES.filter((role) => role === value || !without.includes(role)).map((role) => (
        <option key={role} value={role}>
          {ROLE_TEXT[role].label}
        </option>
      ))}
    </Select>
  )
}
