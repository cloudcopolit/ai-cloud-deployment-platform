'use client'

import { Field } from '@/components/app/field'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useSignIn } from './use-sign-in'

export function EmailLogin({ next }: { next: string }) {
  const { busy, error, signIn } = useSignIn(next)
  return (
    <form
      className="space-y-3 border-t pt-5"
      onSubmit={(event) => {
        event.preventDefault()
        const form = new FormData(event.currentTarget)
        void signIn('/auth/email-login', {
          email: form.get('email'),
          name: form.get('name') || undefined
        })
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Email" error={error}>
          {(control) => <Input {...control} name="email" type="email" required autoComplete="email" />}
        </Field>
        <Field label="Name" optional>
          {(control) => <Input {...control} name="name" autoComplete="name" />}
        </Field>
      </div>
      <Button type="submit" variant="outline" disabled={busy}>
        {busy ? 'Signing in…' : 'Sign in with an address'}
      </Button>
    </form>
  )
}
