'use client'

import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { useState } from 'react'
import { ChevronRight, Menu } from 'lucide-react'

import { ThemeToggle } from '@/components/app/theme'
import { SpriteIcon, type IconName } from '@/components/brand/icons'
import { Logo } from '@/components/brand/logo'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Select } from '@/components/ui/select'
import { cn } from '@/lib/utils'
import { CommandPalette } from './command-palette'

/** The states each page can be shown in. */
const STATES: Record<string, [string, string][]> = {
  '/design/overview': [['', 'A normal morning'], ['calm', 'Nothing to do'], ['loading', 'Loading'], ['empty', 'First visit'], ['error', 'API away']],
  '/design/plan': [['', 'Waits for you'], ['second', 'Needs a second person'], ['viewer', 'You may not approve'], ['safe', 'Nothing dangerous'], ['approved', 'Approved'], ['rejected', 'Rejected']],
  '/design/environment': [['', 'Healthy, a plan waits'], ['failing', 'Does not answer'], ['loading', 'Loading'], ['new', 'Nothing runs yet']]
}

const CRUMBS: Record<string, string[]> = {
  '/design': ['Prototype'],
  '/design/overview': ['Overview'],
  '/design/plan': ['Bookshop', 'production', 'Release 8c21f4e'],
  '/design/environment': ['Bookshop', 'production'],
  '/design/components': ['Components']
}

type Item = { label: string; icon: IconName; href?: string }
const MAIN: Item[] = [
  { label: 'Overview', icon: 'ui-home', href: '/design/overview' },
  { label: 'Deployments', icon: 'ui-rocket' },
  { label: 'Connections', icon: 'ui-plug' },
  { label: 'Team', icon: 'ui-user' },
  { label: 'Guide', icon: 'ui-book-open' }
]
const PROJECT: Item[] = [
  { label: 'production', icon: 'ui-shield', href: '/design/environment' },
  { label: 'staging', icon: 'ui-layers' },
  { label: 'mariam-dev', icon: 'ui-layers' }
]

/** "/design/plan/approved" is the page "/design/plan" in the state "approved". */
function usePlace() {
  const [, design = '', name, state = ''] = usePathname().split('/')
  return { page: name ? `/${design}/${name}` : `/${design}`, state }
}

function NavItem({ item, inset }: { item: Item; inset?: boolean }) {
  const { page } = usePlace()
  const active = item.href === page || (item.href === '/design/environment' && page === '/design/plan')
  const look = cn(
    'flex min-h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm pointer-coarse:min-h-11',
    inset && 'ps-4',
    active ? 'bg-secondary font-medium' : 'text-muted-foreground'
  )
  const content = (
    <>
      <SpriteIcon name={item.icon} className="size-4" />
      <span className="truncate">{item.label}</span>
    </>
  )
  if (!item.href) return <span className={look} title="Not part of the prototype">{content}</span>
  return (
    <Link href={item.href} aria-current={active ? 'page' : undefined} className={cn(look, 'hover:bg-secondary hover:text-foreground')}>
      {content}
    </Link>
  )
}

function Navigation() {
  return (
    <div className="space-y-5">
      <Select aria-label="Team" defaultValue="nile" className="bg-background font-medium">
        <option value="nile">Nile Books</option>
        <option value="own">Omar’s own team</option>
      </Select>
      <nav aria-label="Main" className="space-y-5">
        <ul className="space-y-0.5">
          {MAIN.map((item) => (
            <li key={item.label}>
              <NavItem item={item} />
            </li>
          ))}
        </ul>
        <div>
          <p className="px-2.5 pb-1 text-xs text-muted-foreground">Bookshop</p>
          <ul className="space-y-0.5">
            {PROJECT.map((item) => (
              <li key={item.label}>
                <NavItem item={item} inset />
              </li>
            ))}
          </ul>
        </div>
      </nav>
    </div>
  )
}

function ReviewBar({ reveal, setReveal, rtl, setRtl }: { reveal: boolean; setReveal: (on: boolean) => void; rtl: boolean; setRtl: (on: boolean) => void }) {
  const { page, state } = usePlace()
  const router = useRouter()
  const states = STATES[page]
  return (
    <aside aria-label="Review" className="flex flex-wrap items-center gap-x-5 gap-y-1 border-b bg-muted px-4 py-1.5 text-xs print:hidden">
      <Link href="/design" className="inline-flex min-h-6 items-center font-medium underline underline-offset-4">
        Prototype, invented data
      </Link>
      {states ? (
        <label className="flex items-center gap-2">
          State
          <select
            value={state}
            onChange={(event) => router.replace(event.target.value ? `${page}/${event.target.value}` : page, { scroll: false })}
            className="h-6 rounded-sm border border-input bg-background px-1"
          >
            {states.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <label className="flex min-h-6 items-center gap-1.5">
        <input type="checkbox" className="accent-primary" checked={reveal} onChange={(event) => setReveal(event.target.checked)} />
        Show what needs new API
      </label>
      <label className="flex min-h-6 items-center gap-1.5">
        <input type="checkbox" className="accent-primary" checked={rtl} onChange={(event) => setRtl(event.target.checked)} />
        Right to left
      </label>
    </aside>
  )
}

export function Frame({ children }: { children: React.ReactNode }) {
  const { page } = usePlace()
  const [menu, setMenu] = useState(false)
  const [reveal, setReveal] = useState(false)
  const [rtl, setRtl] = useState(false)
  const crumbs = CRUMBS[page] ?? []
  return (
    <div data-design="next" data-reveal={reveal} dir={rtl ? 'rtl' : 'ltr'} className="min-h-svh bg-background text-foreground">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-foreground text-sm text-background focus:not-sr-only focus:fixed focus:start-3 focus:top-3 focus:px-3 focus:py-2"
      >
        Skip to the content
      </a>
      <ReviewBar reveal={reveal} setReveal={setReveal} rtl={rtl} setRtl={setRtl} />
      <div className="flex">
        <aside aria-label="Sidebar" className="sticky top-0 hidden h-svh w-60 shrink-0 space-y-6 overflow-y-auto border-e bg-sidebar p-4 lg:block print:hidden">
          <Link href="/design/overview" aria-label="CloudPilot overview" className="block px-1.5">
            <Logo className="h-6" priority />
          </Link>
          <Navigation />
        </aside>
        <div className="min-w-0 flex-1">
          <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b bg-background px-4 sm:px-6 print:hidden">
            <Dialog open={menu} onOpenChange={setMenu}>
              <DialogTrigger asChild>
                <Button variant="ghost" size="icon" className="-ms-2 lg:hidden" aria-label="Menu">
                  <Menu className="size-5" aria-hidden />
                </Button>
              </DialogTrigger>
              <DialogContent
                aria-describedby={undefined}
                className="start-0 top-0 h-svh max-w-72 translate-x-0 translate-y-0 content-start gap-5 rounded-none rtl:translate-x-0"
                onClick={(event) => {
                  if ((event.target as HTMLElement).closest('a')) setMenu(false)
                }}
              >
                <DialogTitle>Menu</DialogTitle>
                <Navigation />
              </DialogContent>
            </Dialog>
            <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
              <ol className="flex items-center gap-1 text-sm">
                {crumbs.map((crumb, i) => (
                  <li key={crumb} className={cn('flex min-w-0 items-center gap-1', i < crumbs.length - 1 && 'text-muted-foreground max-sm:hidden')}>
                    {i ? <ChevronRight className="size-3.5 shrink-0 text-muted-foreground max-sm:hidden rtl:rotate-180" aria-hidden /> : null}
                    <span className="truncate" aria-current={i === crumbs.length - 1 ? 'page' : undefined}>
                      {crumb}
                    </span>
                  </li>
                ))}
              </ol>
            </nav>
            <CommandPalette />
            <ThemeToggle />
          </header>
          <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[84rem] space-y-8 px-4 py-6 outline-none sm:px-6 lg:px-8">
            {children}
          </main>
        </div>
      </div>
    </div>
  )
}
