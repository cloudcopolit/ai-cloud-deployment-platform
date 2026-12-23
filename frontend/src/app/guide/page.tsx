import type { Metadata } from 'next'
import Link from 'next/link'
import { cookies } from 'next/headers'
import { Suspense } from 'react'

import { ErrorState } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { PageLinkSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { inBothLanguages } from '@/lib/text/metadata'
import { LANGUAGES } from '@/lib/text/language'
import { getText } from '@/lib/text/server'
import { GuideSearch } from './_components/search'

export async function generateMetadata(): Promise<Metadata> {
  const t = await getText()
  return {
    title: t('Guide'),
    description: t(
      'How to deploy a GitHub repository to your own AWS account or server with CloudPilot, and what to do when something fails.'
    ),
    ...inBothLanguages(t, '/guide')
  }
}

export default async function GuidePage() {
  const t = await getText()
  return (
    <div className="space-y-8">
      <div className="max-w-2xl space-y-2">
        <h1 className="font-brand text-4xl font-semibold sm:text-5xl">{t('Guide')}</h1>
        <p className="text-lg text-muted-foreground">
          {t('From a repository to a running application, and what to do when something fails.')}
        </p>
      </div>
      <Suspense fallback={null}>
        <SearchForMembers />
      </Suspense>
      <Suspense fallback={<Skeleton className="h-96 w-full rounded-xl" />}>
        <Pages />
      </Suspense>
    </div>
  )
}

/** Search asks the API, which knows people who are signed in. */
async function SearchForMembers() {
  return (await cookies()).has('access_token') ? <GuideSearch /> : null
}

async function Pages() {
  const t = await getText()
  const pages = await apiGet(`/guide?language=${t.language}`, PageLinkSchema.array())
  if (!pages.ok) return <ErrorState failure={pages} />
  const inEnglish = (page: { language: string }) => Number(page.language !== t.language)
  const readableFirst = (a: { language: string }, b: { language: string }) => inEnglish(a) - inEnglish(b)
  return (
    <ul className="grid gap-x-8 sm:grid-cols-2">
      {pages.data.toSorted(readableFirst).map((page) => (
        <li
          key={page.slug}
          lang={page.language}
          dir={LANGUAGES[page.language].direction}
          className="relative border-t py-4 hover:border-foreground"
        >
          <h2 className="text-lg font-semibold">
            <Link href={t.to(`/guide/${page.slug}`)} className="after:absolute after:inset-0">
              {page.title}
            </Link>
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">{page.summary}</p>
          {page.language === t.language ? null : (
            <p lang={t.language} className="mt-1 text-xs text-muted-foreground">
              {t('In English')}
            </p>
          )}
        </li>
      ))}
    </ul>
  )
}
