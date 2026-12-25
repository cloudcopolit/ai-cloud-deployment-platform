import type { Metadata } from 'next'
import { headers } from 'next/headers'

import { Moves } from '@/components/motion/moves'
import { Title } from '@/components/motion/parts'
import { Footer } from '@/components/public/footer'
import { LandingHeader } from '@/components/public/landing/header'
import { Hero } from '@/components/public/landing/hero'
import { Band, BuiltOnAws, Control, Places, Skipped, Start } from '@/components/public/landing/parts'
import { Route } from '@/components/public/landing/route'
import { StackRows } from '@/components/public/landing/stack-rows'
import { StackLogo } from '@/components/public/landing/logos'
import { Talk } from '@/components/public/landing/talk'
import { Times } from '@/components/public/landing/times'
import { BRAND_FONT } from '@/lib/brand-font'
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

/** The start page. It is black for everybody (components/app/theme.tsx); the class says so once more
 *  for a browser without script. */
export default async function LandingPage() {
  const nonce = (await headers()).get('x-nonce') ?? undefined
  const t = await getText()
  return (
    <div className={cn(BRAND_FONT, 'dark flex min-h-svh flex-col bg-background text-foreground')}>
      <script nonce={nonce} type="application/ld+json" dangerouslySetInnerHTML={{ __html: structuredData(t) }} />
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-foreground text-sm text-background focus:not-sr-only focus:fixed focus:start-3 focus:top-3 focus:px-3 focus:py-2"
      >
        {t('Skip to the content')}
      </a>
      <LandingHeader />
      <main id="main" className="flex-1">
        <Hero />
        <BuiltOnAws />
        <Band
          id="stack"
          title="Bring the stack you already have"
          intro="With a Dockerfile, it runs as you wrote it. Without one, CloudPilot writes it for you."
          wide
        >
          <StackRows />
        </Band>
        <Skipped />
        <Route />
        <section aria-labelledby="ask" className="border-t bg-card py-20 sm:py-24">
          <div className="mx-auto grid max-w-6xl items-center gap-x-16 gap-y-10 px-4 sm:px-6 md:grid-cols-2">
            <div>
              <StackLogo name="mcp" className="size-10" />
              <Title id="ask" className="mt-5 text-4xl leading-none sm:text-6xl rtl:leading-snug rtl:sm:text-5xl">
                {t('Ask from your editor. Approve on CloudPilot.')}
              </Title>
              <p className="mt-5 max-w-md text-lg text-muted-foreground">
                {t('Connect an AI assistant over MCP. It can look at your apps and prepare a plan. It can never approve one.')}
              </p>
            </div>
            <Talk />
          </div>
        </section>
        <Band
          id="times"
          title="Timed on a real AWS account"
          intro="First deployment of three public repositories, from build to a checked address. The price is what AWS charges a month."
        >
          <Times />
          <p className="mt-4 text-sm text-muted-foreground">
            {t('Measured on 24 December 2026, smallest sizes, Ireland region.')}
          </p>
        </Band>
        <Places />
        <Control />
        <Start />
      </main>
      <Footer
        theme={false}
        note={t('Logos belong to their owners and show what CloudPilot works with. They do not mean a partnership.')}
      />
      <Moves />
      {/* what would follow the scroll stands in the text */}
      <noscript>
        <style>{'[data-inline]{display:block!important}[data-pinned]{display:none!important}'}</style>
      </noscript>
    </div>
  )
}
