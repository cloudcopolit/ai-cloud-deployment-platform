'use client'

import Link from 'next/link'
import { useState, useTransition } from 'react'

import { ErrorState } from '@/components/app/states'
import { Prose } from '@/components/guide/prose'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { apiFetch } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { PassageSchema, type Passage } from '@/lib/api/schemas'
import { useText } from '#text'

/** Finds passages of the guide. Nothing is written by a model: what is shown is what the guide says. */
export function GuideSearch() {
  const t = useText()
  const [found, setFound] = useState<Passage[] | null>(null)
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [busy, start] = useTransition()

  function ask(form: FormData) {
    const question = String(form.get('q') ?? '').trim()
    if (question.length < 2) return
    start(async () => {
      const result = await apiFetch(`/knowledge/search?q=${encodeURIComponent(question)}`, PassageSchema.array())
      setFound(result.ok ? result.data : null)
      setFailure(result.ok ? null : result)
    })
  }

  return (
    <div className="space-y-4">
      <form action={ask} role="search" className="flex gap-2">
        <Input
          name="q"
          type="search"
          aria-label={t('Search the guide')}
          placeholder={t('Ask a question, or paste an error code')}
          maxLength={500}
        />
        <Button type="submit" disabled={busy}>
          {busy ? t('Searching…') : t('Search')}
        </Button>
      </form>
      {failure ? <ErrorState failure={failure} /> : null}
      <div aria-live="polite">
        {found === null ? null : found.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t('The guide has nothing about this. Try other words.')}</p>
        ) : (
          <ol dir="ltr" lang="en" aria-label={t('Answers')} className="space-y-3">
            {found.map((passage) => (
              <li key={`${passage.page}-${passage.anchor}`} className="space-y-2 rounded-xl border bg-card p-4 text-sm">
                <Link
                  href={t.to(`/guide/${passage.page}#${passage.anchor}`)}
                  className="font-medium underline-offset-4 hover:underline"
                >
                  {passage.title}: {passage.heading}
                </Link>
                <Prose text={passage.text} />
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  )
}
