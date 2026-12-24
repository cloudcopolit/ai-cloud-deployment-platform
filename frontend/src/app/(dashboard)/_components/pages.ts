import type { IconName } from '@/components/brand/icons'
import type { Plain } from '@/lib/text/say'

type Page = { href: string; icon: IconName; label: Plain }

export const CONNECTIONS: Page[] = [
  { href: '/aws', icon: 'ui-cloud', label: 'AWS accounts' },
  { href: '/servers', icon: 'ui-server', label: 'Servers' }
]
export const HELP: Page[] = [
  { href: '/agents', icon: 'ui-bot', label: 'Agents' },
  { href: '/guide', icon: 'ui-book-open', label: 'Guide' }
]
