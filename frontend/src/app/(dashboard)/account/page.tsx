import type { Metadata } from 'next'
import Link from '@/components/app/link'
import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { Skeleton } from '@/components/ui/skeleton'
import { getTeams, signedIn } from '@/lib/session'
import { ROLE_TEXT } from '@/lib/permissions'
import { CloseAccount } from './_components/close-account'
import { SignOutEverywhere } from './_components/sessions'

export const metadata: Metadata = { title: 'Your account' }

export default function AccountPage() {
  return (
    <>
      <PageHeader title="Your account" description="What CloudPilot knows about you, and how to leave." />
      <Suspense fallback={<Skeleton className="h-64 w-full rounded-xl" />}>
        <Account />
      </Suspense>
    </>
  )
}

async function Account() {
  const who = await signedIn()
  if (who.state === 'unknown') return <ErrorState failure={who.failure} />
  const { user } = who
  const teams = await getTeams()
  const known = [
    ['Name', user.name],
    ['E-mail address', user.email],
    ['Number of your GitHub, GitLab or Google account', user.github_user_id]
  ]
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Panel
        title="About you"
        description={
          <>
            From GitHub, GitLab or Google, read again each time you sign in. Everything else we keep, and for how long, is in the{' '}
            <Link href="/privacy" className="text-info underline underline-offset-4">
              privacy policy
            </Link>
            .
          </>
        }
      >
        <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[12rem_1fr]">
          {known.map(([name, value]) => (
            <div key={name} className="contents">
              <dt className="text-muted-foreground">{name}</dt>
              <dd className="mb-2 min-w-0 break-words sm:mb-0">{value ?? 'not known'}</dd>
            </div>
          ))}
        </dl>
      </Panel>
      <Panel title="Your teams" description="Leaving one team is on the team's own page.">
        <ul className="divide-y text-sm">
          {(teams.ok ? teams.data : []).map((team) => (
            <li key={team.id} className="flex items-center justify-between gap-3 py-2 first:pt-0 last:pb-0">
              <Link href={`/team/${team.id}`} className="inline-flex min-h-6 items-center truncate font-medium hover:underline">
                {team.name}
              </Link>
              <span className="text-muted-foreground">{ROLE_TEXT[team.role].label}</span>
            </li>
          ))}
        </ul>
      </Panel>
      <Panel
        title="Where you are signed in"
        className="lg:col-span-2"
        description="A session ends after an hour without activity, and after twelve hours in any case. If you lost a device, or used somebody else's, end all of them now."
      >
        <SignOutEverywhere />
      </Panel>
      <Panel
        title="Close your account"
        className="lg:col-span-2"
        description="Your name, e-mail address, picture and login are deleted at once, and your sessions and tokens stop working. The log of your teams keeps what was done, without your name. A team in which you are the only member is closed too, and CloudPilot loses its access to your AWS account and servers."
      >
        <CloseAccount />
      </Panel>
    </div>
  )
}
