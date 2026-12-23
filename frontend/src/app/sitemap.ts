import type { MetadataRoute } from 'next'

import { GUIDE_PAGES } from '@/lib/guide'
import { SITE_URL } from '@/lib/site'

export default function sitemap(): MetadataRoute.Sitemap {
  const guide = ['', ...GUIDE_PAGES.map((page) => `/${page}`)]
  return [
    { url: SITE_URL, changeFrequency: 'weekly', priority: 1 },
    { url: `${SITE_URL}/prices`, changeFrequency: 'monthly', priority: 0.8 },
    ...guide.map((page) => ({ url: `${SITE_URL}/guide${page}`, changeFrequency: 'monthly' as const, priority: 0.7 }))
  ]
}
