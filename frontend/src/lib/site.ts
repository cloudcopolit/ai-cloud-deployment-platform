/** Public address of this installation; links for search engines and previews start with it. */
export const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL ?? 'http://localhost:3000'

export const SITE = {
  name: 'CloudPilot',
  title: 'CloudPilot · From GitHub repository to a running application on your AWS',
  description:
    'CloudPilot reads your GitHub repository, writes the Dockerfile when there is none, shows the exact changes and price, and deploys to your own AWS account after you approve.'
} as const
