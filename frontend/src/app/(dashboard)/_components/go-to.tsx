'use client'

import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import { Search } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import type { Project, Team } from '@/lib/api/schemas'
import { may } from '@/lib/permissions'
import { CONNECTIONS, HELP } from './pages'

type Item = { label: string; href: string }

function groups(teams: Team[], projects: Project[]): { name: string; items: Item[] }[] {
  return [
    {
      name: 'Environments',
      items: projects.flatMap((project) =>
        project.environments.map((one) => ({
          label: `${project.name}, ${one.name}`,
          href: `/projects/${project.id}/environments/${one.id}`
        }))
      )
    },
    { name: 'Projects', items: projects.map((project) => ({ label: project.name, href: `/projects/${project.id}` })) },
    {
      name: 'Pages',
      items: [
        { label: 'Overview', href: '/dashboard' },
        ...projects.map((project) => ({ label: `Deployments of ${project.name}`, href: `/projects/${project.id}/deployments` })),
        ...CONNECTIONS,
        ...teams.map((team) => ({ label: `Members and access of ${team.name}`, href: `/team/${team.id}` })),
        ...teams
          .filter((team) => may(team, 'billing') || team.role === 'ADMIN')
          .map((team) => ({ label: `Billing of ${team.name}`, href: `/team/${team.id}?tab=billing` })),
        ...HELP,
        { label: 'Your account', href: '/account' }
      ]
    }
  ].filter((group) => group.items.length)
}

/** Goes places. It never changes anything: an action belongs on a page that shows what it does. */
export function GoTo({ teams, projects }: { teams: Team[]; projects: Project[] }) {
  const router = useRouter()
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== 'k' || !(event.metaKey || event.ctrlKey)) return
      event.preventDefault()
      setOpen((before) => !before)
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [])

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" className="text-muted-foreground">
          <Search aria-hidden />
          <span className="max-sm:sr-only">Go to</span>
          <kbd aria-hidden className="rounded-sm border px-1 font-mono text-xs max-sm:hidden">
            Ctrl K
          </kbd>
        </Button>
      </DialogTrigger>
      <DialogContent
        aria-describedby={undefined}
        showCloseButton={false}
        className="top-24 translate-y-0 gap-0 overflow-hidden p-0 sm:max-w-lg"
      >
        <DialogTitle className="sr-only">Go to a page, a project or an environment</DialogTitle>
        <Command label="Go to">
          <CommandInput placeholder="Go to a page, a project or an environment" />
          <CommandList>
            <CommandEmpty>Nothing here has this name.</CommandEmpty>
            {groups(teams, projects).map(({ name, items }) => (
              <CommandGroup key={name} heading={name}>
                {items.map((item) => (
                  <CommandItem
                    key={item.href}
                    value={`${name} ${item.label} ${item.href}`}
                    onSelect={() => {
                      setOpen(false)
                      router.push(item.href)
                    }}
                  >
                    {item.label}
                  </CommandItem>
                ))}
              </CommandGroup>
            ))}
          </CommandList>
        </Command>
      </DialogContent>
    </Dialog>
  )
}
