import type { Metadata } from 'next'
import { headers } from 'next/headers'
import Link from 'next/link'

import { PublicFrame } from '@/components/public/frame'
import { PlanSheet } from '@/components/public/plan-sheet'
import { Control, HowItWorks, Places, Understood } from '@/components/public/sections'
import { buttonVariants } from '@/components/ui/button'
import { SITE, SITE_URL } from '@/lib/site'
import { inBothLanguages } from '@/lib/text/metadata'
import type { Say } from '@/lib/text/say'
import { getText } from '@/lib/text/server'
import { cn } from '@/lib/utils'

export async function generateMetadata(): Promise<Metadata> {
  const t = await getText()
  const title = t(SITE.title)
  const description = t(SITE.description)
  return {
    title: { absolute: title },
    description,
    ...inBothLanguages(t, '/'),
    openGraph: { type: 'website', url: t.to('/'), siteName: SITE.name, title, description },
    twitter: { card: 'summary_large_image', title, description }
  }
}

/** What the product is, in the form search engines read. */
const structuredData = (t: Say) =>
  JSON.stringify({
    '@context': 'https://schema.org',
    '@type': 'SoftwareApplication',
    name: SITE.name,
    description: t(SITE.description),
    url: `${SITE_URL}${t.to('/')}`,
    inLanguage: ['en', 'ar'],
    applicationCategory: 'DeveloperApplication',
    operatingSystem: 'Web'
  })

const LARGE = 'h-12 px-5 text-base'

export default async function LandingPage() {
  const nonce = (await headers()).get('x-nonce') ?? undefined
  const t = await getText()
  return (
    <PublicFrame>
      <script nonce={nonce} type="application/ld+json" dangerouslySetInnerHTML={{ __html: structuredData(t) }} />
      <main id="main" className="flex-1">
        <section aria-labelledby="top" className="relative overflow-hidden">
          <div aria-hidden className="bg-grid absolute inset-0 mask-b-from-20% mask-b-to-95% opacity-70" />
          <div className="relative mx-auto grid max-w-6xl items-center gap-x-14 gap-y-12 px-4 pt-14 pb-20 sm:px-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.08fr)] lg:pt-20 lg:pb-24">
            <div>
              <h1
                id="top"
                className="font-brand text-5xl leading-[0.95] font-semibold tracking-tight text-balance sm:text-6xl xl:text-7xl"
              >
                {t('Know what changes in your cloud before it changes')}
              </h1>
              <p className="mt-6 max-w-xl text-lg text-muted-foreground">
                {t(
                  'CloudPilot reads your GitHub repository, works out what it needs to run, and writes the plan: every change, every risk, the monthly price. After you approve, it deploys to your own AWS account or your own server.'
                )}
              </p>
              <div className="mt-8 flex flex-wrap gap-3">
                <Link href={t.to('/login')} className={cn(buttonVariants({ size: 'lg' }), LARGE)}>
                  {t('Start with GitHub')}
                </Link>
                <Link href={t.to('/guide/start')} className={cn(buttonVariants({ size: 'lg', variant: 'outline' }), LARGE)}>
                  {t('Read the first steps')}
                </Link>
              </div>
              <p className="mt-4 text-sm text-muted-foreground">
                {t('Signing in reads your name, picture and e-mail address, nothing else.')}
              </p>
            </div>
            <PlanSheet />
          </div>
        </section>
        <HowItWorks />
        <Places />
        <Control />
        <Understood />
        <section aria-labelledby="start" className="border-t bg-foreground text-background">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-8 px-4 py-14 sm:px-6">
            <h2 id="start" className="max-w-xl font-brand text-4xl leading-none font-semibold text-balance sm:text-5xl">
              {t('See the plan for your own repository')}
            </h2>
            <Link
              href={t.to('/login')}
              className="inline-flex h-12 items-center rounded-lg bg-background px-5 font-medium text-foreground hover:bg-secondary focus-visible:outline-background"
            >
              {t('Start with GitHub')}
            </Link>
          </div>
        </section>
      </main>
    </PublicFrame>
  )
}
