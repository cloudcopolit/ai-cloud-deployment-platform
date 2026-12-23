'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useState } from 'react'
import { Menu, ShieldAlert } from 'lucide-react'

import { ThemeToggle } from '@/components/app/theme'
import { SpriteIcon, type IconName } from '@/components/brand/icons'
import { Logo } from '@/components/brand/logo'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import type { Project, Team } from '@/lib/api/schemas'
import { may, ROLE_TEXT } from '@/lib/permissions'
import { cn } from '@/lib/utils'
import type { User } from '@/lib/validations/auth'
import { LogoutButton } from './logout-button'
import { CONNECTIONS, HELP } from './pages'

export interface NavigationData {
  /** null while the API does not answer */
  user: User | null
  teams: Team[]
  projects: Project[]
}

function NavLink({
  href,
  icon,
  active,
  inset = false,
  children
}: {
  href: string
  icon?: IconName
  active: boolean
  inset?: boolean
  children: React.ReactNode
}) {
  return (
    <li>
      <Link
        href={href}
        aria-current={active ? 'page' : undefined}
        className={cn(
          'flex min-h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm hover:bg-secondary hover:text-foreground pointer-coarse:min-h-11',
          inset && 'ps-9',
          active ? 'bg-secondary font-medium text-foreground' : 'text-muted-foreground'
        )}
      >
        {icon ? <SpriteIcon name={icon} className="size-4 shrink-0" /> : null}
        {children}
      </Link>
    </li>
  )
}

/** A project, and under it its environments while somebody works in it. */
function ProjectLinks({ project }: { project: Project }) {
  const pathname = usePathname()
  const home = `/projects/${project.id}`
  const inside = pathname === home || pathname.startsWith(`${home}/`)
  return (
    <>
      <NavLink href={home} icon="ui-folder" active={pathname === home}>
        <span className="truncate">{project.name}</span>
      </NavLink>
      {inside
        ? project.environments.map((one) => (
            <NavLink
              key={one.id}
              href={`${home}/environments/${one.id}`}
              active={pathname === `${home}/environments/${one.id}`}
              inset
            >
              <span className="truncate">{one.name}</span>
              {one.size === 'production' ? <ShieldAlert className="ms-auto size-3.5 shrink-0" aria-label="production" /> : null}
            </NavLink>
          ))
        : null}
      {inside ? (
        <NavLink href={`${home}/deployments`} active={pathname.startsWith(`${home}/deployments`)} inset>
          <span className="truncate">Deployments</span>
        </NavLink>
      ) : null}
    </>
  )
}

function Group({ label, detail, children }: { label: string; detail?: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="flex items-baseline justify-between gap-2 px-2.5 pb-1 text-xs text-muted-foreground">
        <span className="truncate font-medium">{label}</span>
        {detail}
      </p>
      <ul className="space-y-0.5">{children}</ul>
    </div>
  )
}

function Pages({ teams, projects }: Pick<NavigationData, 'teams' | 'projects'>) {
  const pathname = usePathname()
  return (
    <nav aria-label="Main" className="space-y-5">
      <ul>
        <NavLink href="/dashboard" icon="ui-home" active={pathname === '/dashboard'}>
          Overview
        </NavLink>
      </ul>
      {teams.map((team) => (
        <Group key={team.id} label={team.name} detail={ROLE_TEXT[team.role].label}>
          {projects
            .filter((project) => project.team_id === team.id)
            .map((project) => (
              <ProjectLinks key={project.id} project={project} />
            ))}
          {team.client ? (
            <NavLink
              href={`/team/${team.id}/clients/${team.client.id}/report`}
              icon="ui-book-open"
              active={pathname === `/team/${team.id}/clients/${team.client.id}/report`}
            >
              Monthly report
            </NavLink>
          ) : null}
          <NavLink href={`/team/${team.id}`} icon="ui-user" active={pathname === `/team/${team.id}`}>
            Members and access
          </NavLink>
        </Group>
      ))}
      {teams.length === 0 || teams.some((team) => may(team, 'team')) ? (
        <Group label="Where applications run">
          {CONNECTIONS.map(({ href, icon, label }) => (
            <NavLink key={href} href={href} icon={icon} active={pathname === href}>
              {label}
            </NavLink>
          ))}
        </Group>
      ) : null}
      <Group label="To read">
        {HELP.map(({ href, icon, label }) => (
          <NavLink key={href} href={href} icon={icon} active={pathname === href}>
            {label}
          </NavLink>
        ))}
      </Group>
    </nav>
  )
}

function Me({ user }: { user: User }) {
  const display = user.name ?? user.email ?? 'Your account'
  const initials = display
    .split(' ')
    .map((part) => part[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()
  return (
    <div className="flex items-center gap-1 border-t p-3">
      <Link
        href="/account"
        className="flex min-h-11 min-w-0 flex-1 items-center gap-2.5 rounded-lg px-1.5 hover:bg-secondary"
        title="Your account"
      >
        <Avatar className="size-7">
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
    <aside
      aria-label="Sidebar"
      className="sticky top-0 hidden h-svh w-60 shrink-0 flex-col border-e bg-sidebar lg:flex print:hidden"
    >
      <div className="flex h-14 shrink-0 items-center px-5">
        <Link href="/dashboard" aria-label="CloudPilot overview">
          <Logo className="h-6" priority />
        </Link>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-3 py-2">
        <Pages teams={teams} projects={projects} />
      </div>
      {user ? <Me user={user} /> : null}
    </aside>
  )
}

/** The same on a small screen, behind a button. */
export function MobileMenu({ user, teams, projects }: NavigationData) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="ghost" size="icon" className="-ms-2 lg:hidden" aria-label="Menu">
          <Menu className="size-5" aria-hidden />
        </Button>
      </DialogTrigger>
      <DialogContent
        aria-describedby={undefined}
        className="start-0 top-0 flex h-svh max-w-72 translate-x-0 translate-y-0 flex-col gap-0 rounded-none bg-sidebar p-0 rtl:translate-x-0"
        // a link leads to another page of the same application, which would leave the menu open
        onClick={(event) => {
          if ((event.target as HTMLElement).closest('a')) setOpen(false)
        }}
      >
        <DialogTitle className="flex h-14 shrink-0 items-center px-5">Menu</DialogTitle>
        <div className="min-h-0 flex-1 overflow-y-auto px-3 py-2">
          <Pages teams={teams} projects={projects} />
        </div>
        <div className="flex justify-between gap-3 border-t px-5 py-3 text-sm sm:hidden">
          <span className="self-center">Theme</span>
          <ThemeToggle />
        </div>
        {user ? <Me user={user} /> : null}
      </DialogContent>
    </Dialog>
  )
}
