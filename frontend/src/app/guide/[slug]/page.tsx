import type { Metadata } from 'next'
import Link from 'next/link'
import { notFound } from 'next/navigation'
import { cache, Suspense } from 'react'

import { ErrorState } from '@/components/app/states'
import { Prose } from '@/components/guide/prose'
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
    <Suspense fallback={<Skeleton className="h-[40rem] w-full" />}>
      <Article params={params} />
    </Suspense>
  )
}

async function Article({ params }: { params: Params }) {
  const { slug } = await params
  const page = await readPage(slug)
  if (!page.ok) {
    if (page.kind === 'not_found') notFound()
    return <ErrorState failure={page} />
  }
  const { title, summary, sections } = page.data
  return (
    <div className="grid gap-10 lg:grid-cols-[14rem_minmax(0,1fr)]">
      <nav aria-label="On this page" className="h-fit text-sm lg:sticky lg:top-20">
        <Link href="/guide" className="text-muted-foreground hover:text-foreground">
          All pages
        </Link>
        <ul className="mt-3 max-h-[70vh] space-y-1.5 overflow-y-auto border-l pl-3">
          {sections.map((section) => (
            <li key={section.anchor}>
              <a href={`#${section.anchor}`} className="text-muted-foreground hover:text-foreground">
                {section.heading}
              </a>
            </li>
          ))}
        </ul>
      </nav>
      <article className="max-w-3xl space-y-10">
        <ScrollToHash />
        <header className="space-y-2 border-b pb-6">
          <h1 className="font-display text-3xl font-semibold sm:text-4xl">{title}</h1>
          <p className="text-lg text-muted-foreground">{summary}</p>
        </header>
        {sections.map((section) => (
          <section key={section.anchor} id={section.anchor} className="scroll-mt-20 space-y-3">
            {/* an error message links to its code */}
            {section.codes.map((code) => (
              <span key={code} id={code} className="block scroll-mt-20" />
            ))}
            <h2 className="font-display text-xl font-semibold">{section.heading}</h2>
            {section.codes.length ? (
              <p className="font-mono text-xs text-muted-foreground">{section.codes.join(' · ')}</p>
            ) : null}
            <Prose text={section.text} />
          </section>
        ))}
      </article>
    </div>
  )
}
