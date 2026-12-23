import type { Metadata } from 'next'
import { notFound } from 'next/navigation'
import { cache, Suspense } from 'react'

import { ErrorState } from '@/components/app/states'
import { Article } from '@/components/guide/article'
import { Skeleton } from '@/components/ui/skeleton'
import { GuidePageSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'

import { ScrollToHash } from '../_components/scroll-to-hash'

type Params = Promise<{ slug: string }>

const readPage = cache((slug: string) => apiGet(`/guide/${encodeURIComponent(slug)}`, GuidePageSchema))

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { slug } = await params
  const page = await readPage(slug)
  if (!page.ok) return { title: 'Guide' }
  return {
    title: page.data.title,
    description: page.data.summary,
    alternates: { canonical: `/guide/${page.data.slug}` }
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
  const { slug } = await params
  const page = await readPage(slug)
  if (!page.ok) {
    if (page.kind === 'not_found') notFound()
    return <ErrorState failure={page} />
  }
  return (
    <Article {...page.data} back={{ href: '/guide', label: 'All pages' }}>
      <ScrollToHash />
    </Article>
  )
}
