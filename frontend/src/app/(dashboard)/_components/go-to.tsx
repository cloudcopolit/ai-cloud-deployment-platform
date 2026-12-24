'use client'

import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import { Search } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { OverviewSchema, PageLinkSchema, type Project, type Team } from '@/lib/api/schemas'
import { deploymentStatus } from '@/lib/deployments/status'
import { shortSha } from '@/lib/format'
import { may } from '@/lib/permissions'
import { useLive } from '@/lib/query/use-live'
import { CONNECTIONS, HELP } from './pages'

type Item = { label: string; href: string }

function placesIn(teams: Team[], projects: Project[]): { name: string; items: Item[] }[] {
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
  ]
}

/** What the page does not know already. Asked once the window is open. */
function useMorePlaces(open: boolean): { name: string; items: Item[] }[] {
  const changes = useLive({ path: open ? '/overview' : null, about: 'go to', schema: OverviewSchema })
  const guide = useLive({ path: open ? '/guide?language=en' : null, schema: PageLinkSchema.array() })
  return [
    {
      name: 'Last deployments',
      items: (changes.data?.recent ?? []).map((one) => ({
        label: `${one.project_name}, ${one.environment.name}, ${shortSha(one.commit_sha)}: ${deploymentStatus(one.status).label}`,
        href: `/projects/${one.project_id}/deployments/${one.id}`
      }))
    },
    { name: 'Guide', items: (guide.data ?? []).map((page) => ({ label: page.title, href: `/guide/${page.slug}` })) }
  ]
}

/** Goes places. It never changes anything: an action belongs on a page that shows what it does. */
export function GoTo({ teams, projects }: { teams: Team[]; projects: Project[] }) {
  const router = useRouter()
  const [open, setOpen] = useState(false)
  const groups = [...placesIn(teams, projects), ...useMorePlaces(open)].filter((group) => group.items.length)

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
        <DialogTitle className="sr-only">Go to a page, a project, a deployment or the guide</DialogTitle>
        <Command label="Go to">
          <CommandInput placeholder="Go to a page, a project, a deployment or the guide" />
          <CommandList>
            <CommandEmpty>Nothing here has this name.</CommandEmpty>
            {groups.map(({ name, items }) => (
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
