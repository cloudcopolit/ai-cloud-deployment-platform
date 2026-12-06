'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { Mail } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { apiFetch } from '@/lib/api/client'
import { z } from 'zod'

const TokenSchema = z.object({ access_token: z.string() })

export function EmailLogin() {
  const router = useRouter()
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!email.trim() || busy) return
    setBusy(true)
    setError(null)
    const res = await apiFetch('/auth/email-login', TokenSchema, {
      method: 'POST',
      body: { email: email.trim(), name: name.trim() || undefined }
    })
    setBusy(false)
    if (!res.ok) {
      setError(res.message)
      return
    }
    router.push('/dashboard')
    router.refresh()
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3 rounded-xl border p-4">
      <div className="space-y-1">
        <p className="flex items-center gap-1.5 text-sm font-medium">
          <Mail className="size-4 text-muted-foreground" aria-hidden />
          Continue with Email / Gmail
        </p>
        <p className="text-xs text-muted-foreground">
          Enter any email or Gmail address to sign in or create a new workspace.
        </p>
      </div>
      <div className="space-y-2">
        <div className="space-y-1">
          <Label htmlFor="login-email">Email</Label>
          <Input
            id="login-email"
            type="email"
            required
            placeholder="you@gmail.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            disabled={busy}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="login-name">Name (optional)</Label>
          <Input
            id="login-name"
            type="text"
            placeholder="Your name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            disabled={busy}
          />
        </div>
      </div>
      {error ? <p className="text-xs text-destructive">{error}</p> : null}
      <Button type="submit" className="w-full" disabled={busy || !email.trim()}>
        {busy ? 'Signing in…' : 'Continue with Email'}
      </Button>
    </form>
  )
}
