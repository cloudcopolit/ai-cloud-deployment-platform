import type { MetadataRoute } from 'next'

import { GUIDE_IN_ARABIC, GUIDE_PAGES } from '@/lib/guide'
import { SITE_URL } from '@/lib/site'
import { inLanguage } from '@/lib/text/language'

/** Names this installation's address, so it cannot be prepared with the image. */
export const dynamic = 'force-dynamic'

type Entry = MetadataRoute.Sitemap[number]

/** Both addresses of a page, and each names the other. */
function both(path: string, rest: Omit<Entry, 'url'>): Entry[] {
  const languages = { en: `${SITE_URL}${path}`, ar: `${SITE_URL}${inLanguage('ar', path || '/')}` }
  return [languages.en, languages.ar].map((url) => ({ url, alternates: { languages }, ...rest }))
}

export default function sitemap(): MetadataRoute.Sitemap {
  const pages = GUIDE_PAGES.flatMap((page) => {
    const entry = { changeFrequency: 'monthly' as const, priority: 0.7 }
    return GUIDE_IN_ARABIC.has(page) ? both(`/guide/${page}`, entry) : [{ url: `${SITE_URL}/guide/${page}`, ...entry }]
  })
  return [
    ...both('', { changeFrequency: 'weekly', priority: 1 }),
    ...both('/prices', { changeFrequency: 'monthly', priority: 0.8 }),
    ...both('/guide', { changeFrequency: 'monthly', priority: 0.7 }),
    ...pages
  ]
}
