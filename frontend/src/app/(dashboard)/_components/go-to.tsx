'use client'

import { useEffect, useState } from 'react'
import { Search } from 'lucide-react'

import { useGo } from '@/components/app/link'
import { Button } from '@/components/ui/button'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { OverviewSchema, PageLinkSchema, type Project, type Team } from '@/lib/api/schemas'
import { deploymentStatus } from '@/lib/deployments/status'
import { shortSha } from '@/lib/format'
import { may } from '@/lib/permissions'
import { useLive } from '@/lib/query/use-live'
import type { Plain, Say } from '@/lib/text/say'
import { useText } from '#text'
import { CONNECTIONS, HELP } from './pages'

type Item = { label: string; href: string }

function placesIn(t: Say, teams: Team[], projects: Project[]): { name: Plain; items: Item[] }[] {
  return [
    {
      name: 'Environments',
      items: projects.flatMap((project) =>
        project.environments.map((one) => ({
          label: t.list([project.name, one.name]),
          href: `/projects/${project.id}/environments/${one.id}`
        }))
      )
    },
    { name: 'Projects', items: projects.map((project) => ({ label: project.name, href: `/projects/${project.id}` })) },
    {
      name: 'Pages',
      items: [
        { label: t('Overview'), href: '/dashboard' },
        ...projects.map((project) => ({
          label: t('Deployments of {project}', { project: project.name }),
          href: `/projects/${project.id}/deployments`
        })),
        ...CONNECTIONS.map(({ label, href }) => ({ label: t(label), href })),
        ...teams.map((team) => ({ label: t('Members and access of {team}', { team: team.name }), href: `/team/${team.id}` })),
        ...teams
          .filter((team) => may(team, 'billing') || team.role === 'ADMIN')
          .map((team) => ({ label: t('Billing of {team}', { team: team.name }), href: `/team/${team.id}?tab=billing` })),
        ...HELP.map(({ label, href }) => ({ label: t(label), href })),
        { label: t('Your account'), href: '/account' }
      ]
    }
  ]
}

/** What the page does not know already. Asked once the window is open. */
function useMorePlaces(open: boolean): { name: Plain; items: Item[] }[] {
  const t = useText()
  const changes = useLive({ path: open ? '/overview' : null, about: 'go to', schema: OverviewSchema })
  const guide = useLive({ path: open ? `/guide?language=${t.language}` : null, schema: PageLinkSchema.array() })
  return [
    {
      name: 'Last deployments',
      items: (changes.data?.recent ?? []).map((one) => ({
        label: t.list([one.project_name, one.environment.name, shortSha(one.commit_sha), t(deploymentStatus(one.status).label)]),
        href: `/projects/${one.project_id}/deployments/${one.id}`
      }))
    },
    { name: 'Guide', items: (guide.data ?? []).map((page) => ({ label: page.title, href: `/guide/${page.slug}` })) }
  ]
}

/** Goes places. It never changes anything: an action belongs on a page that shows what it does. */
export function GoTo({ teams, projects }: { teams: Team[]; projects: Project[] }) {
  const go = useGo()
  const t = useText()
  const [open, setOpen] = useState(false)
  const groups = [...placesIn(t, teams, projects), ...useMorePlaces(open)].filter((group) => group.items.length)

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
          <span className="max-sm:sr-only">{t('Go to')}</span>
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
        <DialogTitle className="sr-only">{t('Go to a page, a project, a deployment or the guide')}</DialogTitle>
        <Command label={t('Go to')}>
          <CommandInput placeholder={t('Go to a page, a project, a deployment or the guide')} />
          <CommandList label={t('Suggestions')}>
            <CommandEmpty>{t('Nothing here has this name.')}</CommandEmpty>
            {groups.map(({ name, items }) => (
              <CommandGroup key={name} heading={t(name)}>
                {items.map((item) => (
                  <CommandItem
                    key={item.href}
                    value={`${name} ${t(name)} ${item.label} ${item.href}`}
                    onSelect={() => {
                      setOpen(false)
                      go(item.href)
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
