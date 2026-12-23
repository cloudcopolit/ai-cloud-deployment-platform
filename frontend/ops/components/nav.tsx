'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import {
  Activity,
  Bot,
  Building2,
  Gauge,
  LogOut,
  Megaphone,
  Receipt,
  ScrollText,
  Server,
  Tags,
  ToggleRight,
  UserCheck,
  Users
} from 'lucide-react'

import { Button } from '@/components/ui/button'
import { loadPage } from '@/lib/load-page'
import { act } from '~/lib/act'

const PAGES = [
  { href: '/', label: 'Overview', Icon: Gauge, needs: 'platform' },
  { href: '/customers', label: 'Customers', Icon: Building2, needs: 'customers' },
  { href: '/billing', label: 'Billing', Icon: Receipt, needs: 'billing' },
  { href: '/prices', label: 'Prices', Icon: Tags, needs: 'billing' },
  { href: '/work', label: 'Work', Icon: Activity, needs: 'work' },
  { href: '/servers', label: 'Servers', Icon: Server, needs: 'work' },
  { href: '/ai', label: 'Language models', Icon: Bot, needs: 'platform' },
  { href: '/switches', label: 'Switches', Icon: ToggleRight, needs: 'platform' },
  { href: '/announcements', label: 'Announcements', Icon: Megaphone, needs: 'platform' },
  { href: '/changes', label: 'Second person', Icon: UserCheck, needs: null },
  { href: '/staff', label: 'Staff', Icon: Users, needs: 'staff' },
  { href: '/log', label: 'Log', Icon: ScrollText, needs: 'staff' }
]

export function Nav({ permissions, waiting }: { permissions: string[]; waiting: number }) {
  const path = usePathname()
  return (
    <nav aria-label="Pages" className="flex gap-0.5 overflow-x-auto px-3 py-2 lg:flex-col">
      {PAGES.filter((page) => page.needs === null || permissions.includes(page.needs)).map(({ href, label, Icon }) => {
        const here = href === '/' ? path === '/' : path.startsWith(href)
        return (
          <Link
            key={href}
            href={href}
            aria-current={here ? 'page' : undefined}
            className={`flex min-h-9 shrink-0 items-center gap-2.5 rounded-lg px-2.5 text-sm hover:bg-secondary hover:text-foreground pointer-coarse:min-h-11 ${
              here ? 'bg-secondary font-medium text-foreground' : 'text-muted-foreground'
            }`}
          >
            <Icon className="size-4" aria-hidden />
            {label}
            {href === '/changes' && waiting > 0 ? (
              <span className="ms-auto rounded-full bg-primary px-1.5 text-xs text-primary-foreground">
                {waiting}
                <span className="sr-only"> waiting for you</span>
              </span>
            ) : null}
          </Link>
        )
      })}
    </nav>
  )
}

export function SignOut() {
  return (
    <Button
      variant="ghost"
      size="sm"
      onClick={async () => {
        await act('POST', '/auth/logout')
        loadPage('/login')
      }}
    >
      <LogOut aria-hidden /> Sign out
    </Button>
  )
}
