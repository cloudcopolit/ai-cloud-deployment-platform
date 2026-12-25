'use client'

import Link, { useGo } from '@/components/app/link'
import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import { Lock } from 'lucide-react'

import { Field } from '@/components/app/field'
import { SearchField } from '@/components/app/search-field'
import { ErrorState } from '@/components/app/states'
import { ConnectGitLab } from '@/components/code/connect-gitlab'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { apiFetch } from '@/lib/api/client'
import { RemoteProjectSchema, RepositorySchema, type CodeAccess } from '@/lib/api/schemas'
import { looksLikeRepository } from '@/lib/hosts'
import { useLoaded } from '@/lib/use-loaded'

const FoundSchema = RemoteProjectSchema.array()

/** The projects that this person may read at GitLab, the newest work first. */
function FromGitLab({
  teamId,
  account,
  connecting,
  onChoose
}: {
  teamId: string
  account: string
  connecting: string | null
  onChoose: (url: string) => void
}) {
  const [typed, setTyped] = useState('')
  const [asked, setAsked] = useState('')
  useEffect(() => {
    const wait = setTimeout(() => setAsked(typed.trim()), 300)
    return () => clearTimeout(wait)
  }, [typed])
  const { answer } = useLoaded(`/teams/${teamId}/gitlab/projects?search=${encodeURIComponent(asked)}`, FoundSchema)

  return (
    <div className="space-y-3">
      <SearchField
        label="Search your GitLab projects"
        value={typed}
        onChange={setTyped}
        busy={!answer || typed.trim() !== asked}
        status={answer?.ok ? (answer.data.length ? `${answer.data.length} found` : 'Nothing found') : undefined}
      />
      {answer && !answer.ok ? <ErrorState failure={answer} /> : null}
      {answer?.ok && answer.data.length ? (
        <ul aria-label={`Projects of ${account}`} className="max-h-80 divide-y overflow-y-auto rounded-xl border">
          {answer.data.map((found) => (
            <li key={found.url} className="flex items-center justify-between gap-3 px-3.5 py-2">
              <span className="flex min-w-0 items-center gap-2 text-sm">
                <span className="min-w-0 break-words">{found.path}</span>
                {found.private ? <Lock className="size-3.5 shrink-0 text-muted-foreground" aria-label="Private" /> : null}
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={connecting !== null}
                onClick={() => onChoose(found.url)}
              >
                {connecting === found.url ? 'Reading…' : 'Connect'}
                <span className="sr-only"> {found.path}</span>
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      <p className="text-xs text-muted-foreground">
        Read with your account {account}. You can{' '}
        <Link href={`/team/${teamId}#gitlab`} className="underline underline-offset-4">
          change or end this
        </Link>{' '}
        on the page of the team.
      </p>
    </div>
  )
}

/**
 * A repository by its address, wherever it lives. A private one needs a key of the person: the GitHub
 * App, or their GitLab account. People learn that here, where they need it.
 */
export function ConnectRepositoryForm({
  projectId,
  teamId,
  gitlab,
  installGitHubApp
}: {
  projectId: string
  teamId: string
  gitlab: CodeAccess | null
  installGitHubApp: string | null
}) {
  const router = useRouter()
  const go = useGo()
  const [url, setUrl] = useState('')
  const [error, setError] = useState<string>()
  const [connecting, setConnecting] = useState<string | null>(null)

  async function connect(address: string) {
    setConnecting(address)
    setError(undefined)
    const made = await apiFetch(`/projects/${projectId}/repositories`, RepositorySchema, {
      method: 'POST',
      body: { url: address }
    })
    if (!made.ok) {
      setConnecting(null)
      return setError(made.message)
    }
    go(`/projects/${projectId}/repositories/${made.data.id}`)
    router.refresh()
  }

  return (
    <div className="space-y-5">
      <form
        className="flex flex-wrap items-start gap-2"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          const address = url.trim()
          if (!looksLikeRepository(address))
            return setError('Enter the address of a repository, such as https://github.com/owner/repository.')
          void connect(address)
        }}
      >
        <Field
          label="Repository address"
          hint="At GitHub or GitLab. We read its branches, commits and files, and store no source code."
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
        <Button type="submit" className="mt-6.5" disabled={connecting !== null}>
          {connecting === url.trim() ? 'Reading it…' : 'Connect'}
        </Button>
      </form>
      {installGitHubApp ? (
        <section aria-labelledby="private-github" className="space-y-1 border-t pt-4 text-sm">
          <h3 id="private-github" className="font-medium">
            Private, at GitHub
          </h3>
          <p className="text-muted-foreground">
            <a href={installGitHubApp} target="_blank" rel="noreferrer" className="text-foreground underline underline-offset-4">
              Install the CloudPilot GitHub App
            </a>{' '}
            on it first. GitHub asks you which repositories we may read.
          </p>
        </section>
      ) : null}
      {gitlab?.available ? (
        <section aria-labelledby="private-gitlab" className="space-y-3 border-t pt-4 text-sm">
          <h3 id="private-gitlab" className="font-medium">
            {gitlab.mine ? 'At GitLab' : 'Private, at GitLab'}
          </h3>
          {gitlab.mine ? (
            <FromGitLab
              teamId={teamId}
              account={gitlab.mine.account_name}
              connecting={connecting}
              onChoose={(address) => void connect(address)}
            />
          ) : (
            <>
              <p className="text-muted-foreground">
                GitLab asks you, and nothing is pasted. CloudPilot reads only what you choose here, for as long as you are in this
                team.
              </p>
              <ConnectGitLab teamId={teamId} projectId={projectId} />
            </>
          )}
        </section>
      ) : null}
    </div>
  )
}
