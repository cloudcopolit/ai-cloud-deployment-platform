'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'

import { Field } from '@/components/app/field'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { apiFetch } from '@/lib/api/client'
import { RepositorySchema } from '@/lib/api/schemas'

const GITHUB_URL = /^(https?:\/\/(www\.)?github\.com\/|git@github\.com:)?[A-Za-z0-9-]+\/[A-Za-z0-9._-]+(\.git)?\/?$/

export function ConnectRepositoryForm({ projectId }: { projectId: string }) {
  const router = useRouter()
  const [url, setUrl] = useState('')
  const [error, setError] = useState<string>()
  const [busy, setBusy] = useState(false)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!GITHUB_URL.test(url.trim()))
      return setError('Enter a GitHub repository URL such as https://github.com/owner/repository.')
    setBusy(true)
    setError(undefined)
    const made = await apiFetch(`/projects/${projectId}/repositories`, RepositorySchema, {
      method: 'POST',
      body: { url: url.trim() }
    })
    if (!made.ok) {
      setBusy(false)
      return setError(made.message)
    }
    router.push(`/projects/${projectId}/repositories/${made.data.id}`)
    router.refresh()
  }

  return (
    <form onSubmit={submit} className="flex flex-wrap items-start gap-2" noValidate>
      <Field
        label="GitHub repository URL"
        hint="We read its branches, commits and files from GitHub, and store no source code."
        error={error}
        className="min-w-64 flex-1"
      >
        {(control) => (
          <Input
            {...control}
            className="font-mono"
            inputMode="url"
            autoComplete="off"
            spellCheck={false}
            placeholder="https://github.com/owner/repository"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
          />
        )}
      </Field>
      <Button type="submit" className="mt-6.5" disabled={busy}>
        {busy ? 'Reading GitHub…' : 'Connect'}
      </Button>
    </form>
  )
}
