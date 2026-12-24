'use client'

import { useEffect, useState } from 'react'
import { ExternalLink, GitPullRequest } from 'lucide-react'

import { CopyButton } from '@/components/app/copy-button'
import { Disclosure } from '@/components/app/disclosure'
import { CheckboxField } from '@/components/app/field'
import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { CodeProposalSchema, PullRequestCreatedSchema, type CodeProposal } from '@/lib/api/schemas'
import { cn } from '@/lib/utils'

/** A patch as text: added and removed lines carry a sign of their own, not only a color. */
function Patch({ path, patch }: { path: string; patch: string }) {
  return (
    <figure className="overflow-hidden rounded-xl border">
      <figcaption className="flex items-center justify-between border-b bg-muted ps-3.5 pe-1.5 text-xs text-muted-foreground">
        <span className="font-mono">{path}</span>
        <CopyButton text={patch} what="this patch" />
      </figcaption>
      <pre
        tabIndex={0}
        dir="ltr"
        aria-label={`Changes in ${path}`}
        className="max-h-96 overflow-auto py-2.5 font-mono text-[0.8125rem] leading-5"
      >
        <code className="grid min-w-max">
          {patch
            .split('\n')
            .slice(2)
            .map((line, i) => (
              <span
                key={i}
                className={cn(
                  'px-3.5',
                  line.startsWith('+') && 'bg-info/10',
                  line.startsWith('-') && 'bg-muted',
                  line.startsWith('@@') && 'text-muted-foreground'
                )}
              >
                {line || ' '}
              </span>
            ))}
        </code>
      </pre>
    </figure>
  )
}

/**
 * Changes that make the code ready, written by fixed rules: to read, as a patch, or as a pull request
 * that somebody of the team merges. Without anything to change it is not there at all.
 */
export function CodeProposalSection({ analysisId }: { analysisId: string }) {
  const [proposal, setProposal] = useState<CodeProposal | null>(null)
  const [left, setLeft] = useState<Set<string>>(new Set()) // files somebody does not want
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [url, setUrl] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    apiFetch(`/analyses/${analysisId}/proposal`, CodeProposalSchema, { signal: controller.signal })
      .then((answer) => {
        if (!answer.ok) return
        setProposal(answer.data)
        // a Dockerfile of ours works as it is: keeping it is a wish and not a need
        setLeft(new Set(answer.data.files.filter((f) => f.kind === 'dockerfile').map((f) => f.path)))
      })
      .catch(() => undefined) // the page is gone
    return () => controller.abort()
  }, [analysisId])

  if (!proposal || (!proposal.files.length && !proposal.left.length)) return null
  const chosen = proposal.files.filter((f) => !left.has(f.path))
  const patch = chosen.map((f) => f.patch).join('')

  function choose(path: string, wanted: boolean) {
    setLeft((old) => {
      const next = new Set(old)
      if (wanted) next.delete(path)
      else next.add(path)
      return next
    })
  }

  async function open() {
    setBusy(true)
    setFailure(null)
    const answer = await apiFetch(`/analyses/${analysisId}/pull-request`, PullRequestCreatedSchema, {
      method: 'POST',
      body: { paths: chosen.map((f) => f.path) }
    })
    setBusy(false)
    if (answer.ok) setUrl(answer.data.url)
    else setFailure(answer)
  }

  return (
    <Section id="ready" title="Make the code ready">
      <p className="max-w-prose text-sm text-muted-foreground">
        Fixed rules wrote these changes, no language model. Read them; nothing changes in your repository until somebody of your
        team merges them.
      </p>
      <ul className="space-y-3">
        {proposal.files.map((file) => (
          <li key={file.path} className="space-y-1">
            <CheckboxField
              checked={!left.has(file.path)}
              onChange={(event) => choose(file.path, event.target.checked)}
              disabled={busy || url !== null}
            >
              <span dir="ltr" className="font-mono text-[0.8125rem] break-all">
                {file.path}
              </span>
              <span className="block text-muted-foreground">{file.why}</span>
            </CheckboxField>
            <div className="ps-6">
              <Disclosure title={file.kind === 'fix' ? 'What changes' : 'The file'}>
                <Patch path={file.path} patch={file.patch} />
              </Disclosure>
            </div>
          </li>
        ))}
      </ul>
      {proposal.left.length ? (
        <div className="space-y-1 text-sm">
          <p>There is no rule for this yet. The assistant can show you what to change:</p>
          <ul className="list-disc space-y-1 ps-5 text-muted-foreground">
            {proposal.left.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {failure ? <ErrorState failure={failure} /> : null}
      {url ? (
        <p role="status" className="text-sm">
          The pull request is open:{' '}
          <a href={url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline underline-offset-4">
            read and merge it <ExternalLink className="size-3.5" aria-hidden />
          </a>
        </p>
      ) : proposal.files.length ? (
        <div className="flex flex-wrap items-center gap-2">
          {proposal.can_open ? (
            <Button type="button" disabled={busy || !chosen.length} onClick={() => void open()}>
              <GitPullRequest aria-hidden /> {busy ? 'Opening…' : `Open a pull request into ${proposal.into}`}
            </Button>
          ) : (
            <p className="max-w-prose text-sm text-muted-foreground">{proposal.why_not}</p>
          )}
          {chosen.length ? (
            <span className="inline-flex items-center text-sm">
              Patch of {chosen.length} {chosen.length === 1 ? 'file' : 'files'} <CopyButton text={patch} what="the patch" />
            </span>
          ) : null}
        </div>
      ) : null}
    </Section>
  )
}
