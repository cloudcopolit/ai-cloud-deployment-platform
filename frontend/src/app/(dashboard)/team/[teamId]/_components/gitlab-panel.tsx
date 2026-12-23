import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { Disclosure } from '@/components/app/disclosure'
import { Section } from '@/components/app/section'
import { ErrorState } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { ConnectGitLab } from '@/components/code/connect-gitlab'
import { Button } from '@/components/ui/button'
import type { CodeAccess, CodeConnection, Team } from '@/lib/api/schemas'
import { may } from '@/lib/permissions'
import { useChange } from './use-change'

const repositories = (n: number) => (n === 1 ? 'one repository' : `${n} repositories`)

/** GitLab has nothing like an app on a repository, so it is read with the account of a member (ADR-083). */
export function GitLabPanel({ team, gitlab }: { team: Team; gitlab: CodeAccess }) {
  const { busy, failure, change } = useChange()
  const { mine, others } = gitlab
  const all = mine ? [mine, ...others] : others
  if (!all.length && !(gitlab.available && may(team, 'connections'))) return null

  const end = (one: CodeConnection) => (
    <ConfirmAction
      strength="ask"
      title={`Disconnect ${one.account_name}?`}
      consequences={
        <p>
          {one.repositories
            ? `CloudPilot reads ${repositories(one.repositories)} with it. What runs goes on, but no new commit of them can be deployed until a member who may read them connects GitLab and reads them again.`
            : 'No repository is read with it.'}
        </p>
      }
      cancel="Keep it"
      confirm="Disconnect"
      working="Disconnecting…"
      onConfirm={async () => {
        const gone = await change('DELETE', `/teams/${team.id}/gitlab/${one.id}`, z.unknown())
        if (gone === null) return 'It did not work. The page says why.'
      }}
    >
      <Button variant="outline" size="sm" disabled={busy}>
        Disconnect…<span className="sr-only"> {one.account_name}</span>
      </Button>
    </ConfirmAction>
  )

  return (
    <Section id="gitlab" title="GitLab accounts">
      <p className="max-w-prose text-sm text-muted-foreground">
        CloudPilot reads a GitLab project with the account of the member who connected it, and stops when they leave the team.
      </p>
      {failure ? <ErrorState failure={failure} /> : null}
      {all.length ? (
        <ul className="divide-y rounded-xl border">
          {all.map((one) => (
            <li key={one.id} className="flex flex-wrap items-start justify-between gap-3 p-4 text-sm">
              <div className="min-w-0 space-y-0.5">
                <p className="font-medium break-words">
                  {one.account_name}
                  <span className="font-normal text-muted-foreground">
                    {one === mine ? ' (yours)' : ` (${one.user_name ?? 'a member'})`}
                  </span>
                </p>
                <p className="text-muted-foreground">
                  {one.writes ? 'Reads, shows deployments and hears of pushes' : 'Reads'}; {repositories(one.repositories)}
                </p>
                <p className="text-xs text-muted-foreground">
                  Since <Time at={one.created_at} />
                </p>
              </div>
              {end(one)}
            </li>
          ))}
        </ul>
      ) : null}
      {gitlab.available && may(team, 'connections') ? (
        mine ? (
          <Disclosure title="Allow more or less, or renew it">
            <div className="pt-2">
              <ConnectGitLab teamId={team.id} writes={mine.writes} label="Go to GitLab" />
            </div>
          </Disclosure>
        ) : (
          <ConnectGitLab teamId={team.id} />
        )
      ) : null}
    </Section>
  )
}
