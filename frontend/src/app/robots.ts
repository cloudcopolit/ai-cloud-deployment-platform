import type { MetadataRoute } from 'next'

import { SITE_URL } from '@/lib/site'

/** Names this installation's address, so it cannot be prepared with the image. */
export const dynamic = 'force-dynamic'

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
