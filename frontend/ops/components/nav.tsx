/* eslint-disable @next/next/no-location-assign-relative-destination */
'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import {
  Activity,
  Bot,
  Building2,
  Gauge,
  LogOut,
  ScrollText,
  Server,
  ToggleRight,
  UserCheck,
  Users
} from 'lucide-react'

import { Button } from '@/components/ui/button'
import { act } from '~/lib/act'

const PAGES = [
  { href: '/', label: 'Overview', Icon: Gauge, needs: 'platform' },
  { href: '/customers', label: 'Customers', Icon: Building2, needs: 'customers' },
  { href: '/work', label: 'Work', Icon: Activity, needs: 'work' },
  { href: '/servers', label: 'Servers', Icon: Server, needs: 'work' },
  { href: '/ai', label: 'Language models', Icon: Bot, needs: 'platform' },
  { href: '/switches', label: 'Switches', Icon: ToggleRight, needs: 'platform' },
  { href: '/changes', label: 'Second person', Icon: UserCheck, needs: null },
  { href: '/staff', label: 'Staff', Icon: Users, needs: 'staff' },
  { href: '/log', label: 'Log', Icon: ScrollText, needs: 'staff' }
]

export function Nav({ permissions, waiting }: { permissions: string[]; waiting: number }) {
  const path = usePathname()
  return (
    <nav aria-label="Pages" className="flex gap-1 overflow-x-auto p-2 md:flex-col md:p-3">
      {PAGES.filter((page) => page.needs === null || permissions.includes(page.needs)).map(({ href, label, Icon }) => {
        const here = href === '/' ? path === '/' : path.startsWith(href)
        return (
          <Link
            key={href}
            href={href}
            aria-current={here ? 'page' : undefined}
            className={`flex shrink-0 items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium ${
              here ? 'bg-muted text-foreground' : 'text-muted-foreground hover:bg-muted/60 hover:text-foreground'
            }`}
          >
            <Icon className="size-4" aria-hidden />
            {label}
            {href === '/changes' && waiting > 0 ? (
              <span className="ml-auto rounded-full bg-primary px-1.5 text-xs text-primary-foreground">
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
        window.location.assign('/login')
      }}
    >
      <LogOut aria-hidden /> Sign out
    </Button>
  )
}
