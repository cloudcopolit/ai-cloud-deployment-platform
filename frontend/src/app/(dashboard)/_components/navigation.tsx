'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useState } from 'react'
import { Menu } from 'lucide-react'

import { SpriteIcon, type IconName } from '@/components/brand/icons'
import { Logo } from '@/components/brand/logo'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import type { Project, Team } from '@/lib/api/schemas'
import { ROLE_TEXT } from '@/lib/permissions'
import type { User } from '@/lib/validations/auth'
import { LogoutButton } from './logout-button'

export interface NavigationData {
  /** null while the API does not answer */
  user: User | null
  teams: Team[]
  projects: Project[]
}

const PAGES = [
  { href: '/dashboard', icon: 'ui-home', label: 'Overview' },
  { href: '/agents', icon: 'ui-bot', label: 'Agents' },
  { href: '/aws', icon: 'ui-cloud', label: 'AWS accounts' },
  { href: '/servers', icon: 'ui-server', label: 'Servers' },
  { href: '/guide', icon: 'ui-book-open', label: 'Guide' }
] as const

function NavLink({ href, icon, active, children }: { href: string; icon: IconName; active: boolean; children: string }) {
  return (
    <Link
      href={href}
      className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm ${
        active
          ? 'bg-primary/10 font-medium text-foreground shadow-[inset_2px_0_0_var(--primary)]'
          : 'text-muted-foreground hover:bg-muted hover:text-foreground'
      }`}
      aria-current={active ? 'page' : undefined}
    >
      <SpriteIcon name={icon} className="size-4 shrink-0" />
      <span className="truncate">{children}</span>
    </Link>
  )
}

function Pages({ teams, projects }: Pick<NavigationData, 'teams' | 'projects'>) {
  const pathname = usePathname()
  return (
    <nav aria-label="Main" className="space-y-5">
      <div className="space-y-1">
        {PAGES.map(({ href, icon, label }) => (
          <NavLink key={href} href={href} icon={icon} active={pathname === href}>
            {label}
          </NavLink>
        ))}
      </div>
      {teams.map((team) => {
        const own = projects.filter((project) => project.team_id === team.id)
        return (
          <div key={team.id} className="space-y-1">
            <p className="flex items-center justify-between px-3 text-xs font-medium tracking-wide text-muted-foreground uppercase">
              <span className="truncate">{team.name}</span>
              <span className="font-mono normal-case">{ROLE_TEXT[team.role].label.toLowerCase()}</span>
            </p>
            {own.map((project) => (
              <NavLink
                key={project.id}
                href={`/projects/${project.id}`}
                icon="ui-folder"
                active={pathname.startsWith(`/projects/${project.id}`)}
              >
                {project.name}
              </NavLink>
            ))}
            {own.length ? null : <p className="px-3 py-1 text-xs text-muted-foreground">No projects</p>}
            <NavLink href={`/team/${team.id}`} icon="ui-settings" active={pathname === `/team/${team.id}`}>
              Members and access
            </NavLink>
          </div>
        )
      })}
    </nav>
  )
}

function Me({ user }: { user: User }) {
  const display = user.name ?? user.github_user_id
  const initials = display
    .split(' ')
    .map((part) => part[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()
  return (
    <div className="flex items-center gap-2 border-t p-4">
      <Link
        href="/account"
        className="flex min-w-0 flex-1 items-center gap-3 rounded-lg p-1 hover:bg-muted"
        title="Your account"
      >
        <Avatar className="size-8">
          {user.avatar_url ? <AvatarImage src={user.avatar_url} alt="" /> : null}
          <AvatarFallback>{initials}</AvatarFallback>
        </Avatar>
        <span className="min-w-0">
          <span className="block truncate text-sm font-medium">{display}</span>
          <span className="block truncate text-xs text-muted-foreground">{user.email ?? 'Your account'}</span>
        </span>
      </Link>
      <LogoutButton />
    </div>
  )
}

export function Sidebar({ user, teams, projects }: NavigationData) {
  return (
    <aside className="hidden min-h-svh w-64 shrink-0 flex-col justify-between border-r bg-sidebar md:flex">
      <div className="space-y-6 p-4">
        <Link href="/dashboard" className="block px-2 py-1" aria-label="CloudPilot overview">
          <Logo className="h-7" />
        </Link>
        <Pages teams={teams} projects={projects} />
      </div>
      {user ? <Me user={user} /> : null}
    </aside>
  )
}

/** The same on a phone, behind a button. */
export function MobileMenu({ user, teams, projects }: NavigationData) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="ghost" size="icon" className="-ml-2 md:hidden" aria-label="Menu">
          <Menu className="size-5" aria-hidden />
        </Button>
      </DialogTrigger>
      <DialogContent
        aria-describedby={undefined}
        className="top-0 left-0 flex h-svh max-w-[18rem] translate-x-0 translate-y-0 flex-col justify-between gap-0 rounded-none bg-sidebar p-0"
        // a link leads to another page of the same application, which would leave the menu open
        onClick={(event) => {
          if ((event.target as HTMLElement).closest('a')) setOpen(false)
        }}
      >
        <div className="min-h-0 space-y-6 overflow-y-auto p-4">
          <DialogTitle className="px-2 py-1">Menu</DialogTitle>
          <Pages teams={teams} projects={projects} />
        </div>
        {user ? <Me user={user} /> : null}
      </DialogContent>
    </Dialog>
  )
}
