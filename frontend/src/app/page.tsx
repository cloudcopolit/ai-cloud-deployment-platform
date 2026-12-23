import type { Metadata } from 'next'

import { Navbar } from '@/components/landing/navbar'
import { Hero } from '@/components/landing/hero'
import { HowItWorks } from '@/components/landing/how-it-works'
import { Features } from '@/components/landing/features'
import { Control } from '@/components/landing/control'
import { CTA } from '@/components/landing/cta'
import { Footer } from '@/components/landing/footer'
import { SITE, SITE_URL } from '@/lib/site'

export const metadata: Metadata = {
  title: { absolute: SITE.title },
  alternates: { canonical: '/' },
  openGraph: { type: 'website', url: '/', siteName: SITE.name, title: SITE.title, description: SITE.description },
  twitter: { card: 'summary_large_image', title: SITE.title, description: SITE.description }
}

/** What the product is, in the form search engines read. */
const STRUCTURED_DATA = JSON.stringify({
  '@context': 'https://schema.org',
  '@type': 'SoftwareApplication',
  name: SITE.name,
  description: SITE.description,
  url: SITE_URL,
  applicationCategory: 'DeveloperApplication',
  operatingSystem: 'Web'
})

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-background text-foreground  selection:bg-primary/20">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: STRUCTURED_DATA }} />
      <Navbar />
      <main>
        <Hero />
        <HowItWorks />
        <Features />
        <Control />
        <CTA />
      </main>
      <Footer />
    </div>
  )
}
