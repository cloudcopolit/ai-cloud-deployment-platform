import type { Metadata } from 'next'
import Link from 'next/link'
import { cookies } from 'next/headers'
import { Suspense } from 'react'

import { ErrorState } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { PageLinkSchema } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'
import { GuideSearch } from './_components/search'

export const metadata: Metadata = {
  title: 'Guide',
  description:
    'How to deploy a GitHub repository to your own AWS account or server with CloudPilot, and what to do when something fails.',
  alternates: { canonical: '/guide' }
}

export default function GuidePage() {
  return (
    <div className="space-y-8">
      <div className="max-w-2xl space-y-2">
        <h1 className="font-brand text-4xl font-semibold sm:text-5xl">Guide</h1>
        <p className="text-lg text-muted-foreground">
          From a repository to a running application, and what to do when something fails.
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
  const pages = await apiGet('/guide', PageLinkSchema.array())
  if (!pages.ok) return <ErrorState failure={pages} />
  return (
    <ul className="grid gap-x-8 sm:grid-cols-2">
      {pages.data.map((page) => (
        <li key={page.slug} className="relative border-t py-4 hover:border-foreground">
          <h2 className="text-lg font-semibold">
            <Link href={`/guide/${page.slug}`} className="after:absolute after:inset-0">
              {page.title}
            </Link>
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">{page.summary}</p>
        </li>
      ))}
    </ul>
  )
}
