import type { Metadata } from 'next'

import { Notice } from '@/components/app/states'
import { Article } from '@/components/guide/article'
import { DRAFT_OF, IN_FORCE_SINCE, type LegalText } from '@/lib/legal/draft'

/** A draft is for reading, not for search engines. */
export function legalMetadata(text: LegalText, path: string): Metadata {
  return {
    title: text.title,
    description: text.summary,
    alternates: { canonical: path },
    robots: IN_FORCE_SINCE ? undefined : { index: false }
  }
}

export function Legal({ text }: { text: LegalText }) {
  return (
    <Article {...text}>
      {IN_FORCE_SINCE ? (
        <p className="text-sm text-muted-foreground">In force since {IN_FORCE_SINCE}.</p>
      ) : (
        <Notice tone="warning" title={`Draft of ${DRAFT_OF}, not in force yet`}>
          It describes what CloudPilot does today. A lawyer has to review it, and the words in brackets are still
          missing.
        </Notice>
      )}
    </Article>
  )
}
