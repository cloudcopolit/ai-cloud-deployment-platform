'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'

import { cn } from '@/lib/utils'

/** The three places of a project. */
export function ProjectTabs({ projectId }: { projectId: string }) {
  const pathname = usePathname()
  const base = `/projects/${projectId}`
  const tabs = [
    { label: 'Repositories', href: base, active: pathname === base || pathname.startsWith(`${base}/repositories`) },
    { label: 'Environments', href: `${base}/environments`, active: pathname.startsWith(`${base}/environments`) },
    { label: 'Deployments', href: `${base}/deployments`, active: pathname.startsWith(`${base}/deployments`) }
  ]
  return (
    <nav aria-label="Project" className="flex gap-1 overflow-x-auto border-b">
      {tabs.map((tab) => (
        <Link
          key={tab.href}
          href={tab.href}
          aria-current={tab.active ? 'page' : undefined}
          className={cn(
            'shrink-0 border-b-2 px-3 py-2 text-sm font-medium transition-colors',
            tab.active
              ? 'border-primary text-foreground'
              : 'border-transparent text-muted-foreground hover:text-foreground'
          )}
        >
          {tab.label}
        </Link>
      ))}
    </nav>
  )
}
