import type { MetadataRoute } from 'next'

import { SITE_URL } from '@/lib/site'

/** Only the public pages are for search engines. */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: '*',
      allow: '/',
      disallow: [
        '/dashboard',
        '/projects',
        '/agents',
        '/aws',
        '/login',
        '/servers',
        '/invite',
        '/account',
        '/team',
        '/support',
        '/connect-app'
      ]
    },
    sitemap: `${SITE_URL}/sitemap.xml`
  }
}
