'use client'

import { useState } from 'react'

import { Field } from '@/components/app/field'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import { useSignIn } from './use-sign-in'

/* Seeded by `python -m app.db.seed` (backend/app/db/seed.py). */
const SEEDED = [
  { id: '1001', label: 'Alice — OWNER of Acme Startup' },
  { id: '1002', label: 'Bob — ADMIN of Acme Startup' },
  { id: '1003', label: 'Carol — DEVELOPER of Acme Startup' }
]

export function DevLogin({ next }: { next: string }) {
  const [user, setUser] = useState('1001')
  const { busy, error, signIn } = useSignIn(next)
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault()
        void signIn('/auth/dev-login', { github_user_id: user })
      }}
    >
      <Field label="Sign in as a seeded user" error={error}>
        {(control) => (
          <Select {...control} value={user} onChange={(event) => setUser(event.target.value)}>
            {SEEDED.map(({ id, label }) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Button type="submit" variant="outline" disabled={busy}>
        {busy ? 'Signing in…' : 'Developer sign-in'}
      </Button>
    </form>
  )
}
