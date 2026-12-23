import type { IconName } from '@/components/brand/icons'

type Page = { href: string; icon: IconName; label: string }

export const CONNECTIONS: Page[] = [
  { href: '/aws', icon: 'ui-cloud', label: 'AWS accounts' },
  { href: '/servers', icon: 'ui-server', label: 'Servers' }
]
export const HELP: Page[] = [
  { href: '/agents', icon: 'ui-bot', label: 'Agents' },
  { href: '/guide', icon: 'ui-book-open', label: 'Guide' }
]
