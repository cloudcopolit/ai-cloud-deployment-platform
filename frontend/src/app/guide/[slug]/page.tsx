import type { Metadata } from 'next'
import { notFound } from 'next/navigation'
import { cache, Suspense } from 'react'

import { ErrorState, Notice } from '@/components/app/states'
import { Article } from '@/components/guide/article'
import { Skeleton } from '@/components/ui/skeleton'
import { GuidePageSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { GUIDE_IN_ARABIC } from '@/lib/guide'
import { LANGUAGES, type Language } from '@/lib/text/language'
import { inBothLanguages } from '@/lib/text/metadata'
import { getText } from '@/lib/text/server'

import { ScrollToHash } from '../_components/scroll-to-hash'

type Params = Promise<{ slug: string }>

const readPage = cache((slug: string, language: Language) =>
  apiGet(`/guide/${encodeURIComponent(slug)}?language=${language}`, GuidePageSchema)
)

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const [t, { slug }] = await Promise.all([getText(), params])
  const page = await readPage(slug, t.language)
  if (!page.ok) return { title: t('Guide') }
  const path = `/guide/${page.data.slug}`
  return {
    title: page.data.title,
    description: page.data.summary,
    // a text that exists only in English has one address for search engines
    ...(GUIDE_IN_ARABIC.has(page.data.slug) ? inBothLanguages(t, path) : { alternates: { canonical: path } })
  }
}

export default function GuideArticlePage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<Skeleton className="h-[40rem] w-full rounded-xl" />}>
      <GuideArticle params={params} />
    </Suspense>
  )
}

async function GuideArticle({ params }: { params: Params }) {
  const [t, { slug }] = await Promise.all([getText(), params])
  const page = await readPage(slug, t.language)
  if (!page.ok) {
    if (page.kind === 'not_found') notFound()
    return <ErrorState failure={page} />
  }
  return (
    <div lang={page.data.language} dir={LANGUAGES[page.data.language].direction}>
      <Article {...page.data} back={{ href: t.to('/guide'), label: t('All pages') }}>
        <ScrollToHash />
        {page.data.language === t.language ? null : (
          <div lang={t.language} dir={LANGUAGES[t.language].direction}>
            <Notice title={t('This page is in English')}>
              {t('We have not translated it yet. The names on the buttons are the same in both languages.')}
            </Notice>
          </div>
        )}
      </Article>
    </div>
  )
}
