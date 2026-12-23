import type { Plain } from '@/lib/text/say'

/**
 * Public address of this installation; links for search engines and previews start with it. Read when
 * the server starts and not when it is built: one image serves every address. For the server only.
 */
export const SITE_URL = process.env.SITE_URL ?? 'http://localhost:3000'

export const SITE = {
  name: 'CloudPilot',
  title: 'CloudPilot · Know what changes in your cloud before it changes',
  description:
    'CloudPilot reads your GitHub repository, writes the Dockerfile when there is none, shows every change, risk and price, and deploys to your own AWS account or server after you approve.'
} as const satisfies { name: string; title: Plain; description: Plain }
