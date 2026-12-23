import { Suspense } from 'react'

import { PageHeader } from '@/components/app/page-header'
import { Section } from '@/components/app/section'
import { EmptyState, ErrorState } from '@/components/app/states'
import { Skeleton } from '@/components/ui/skeleton'
import { apiGet } from '@/lib/api/server'
import { getTeams } from '@/lib/session'
import { AwsAccountSchema } from '@/lib/api/schemas'
import { clientNames } from '@/lib/clients'
import { may } from '@/lib/permissions'
import { AwsAccountCard } from './_components/aws-account-card'
import { ConnectAwsForm } from './_components/connect-aws-form'

export const metadata = { title: 'AWS accounts' }

export default function AwsAccountsPage() {
  return (
    <>
      <PageHeader
        title="AWS accounts"
        description="CloudPilot works in your account through a role that you create and can delete at any time. We never ask for keys."
      />
      <Suspense fallback={<Skeleton className="h-64 w-full rounded-xl" />}>
        <Accounts />
      </Suspense>
    </>
  )
}

async function Accounts() {
  const teams = await getTeams()
  if (!teams.ok) return <ErrorState failure={teams} />
  const lists = await Promise.all(
    // somebody of one client has no part in where the team's applications run
    teams.data
      .filter((t) => may(t, 'team'))
      .map(async (t) => {
        const accounts = await apiGet(`/teams/${t.id}/aws-accounts`, AwsAccountSchema.array())
        return { team: t, accounts, clients: await clientNames(t.id, accounts.ok ? accounts.data : []) }
      })
  )
  const adminTeams = teams.data.filter((t) => may(t, 'connections'))

  return (
    <div className="space-y-8">
      {adminTeams.length ? (
        <Section id="connect" title="Connect an account">
          <ConnectAwsForm teams={adminTeams} />
        </Section>
      ) : null}

      {lists.map(({ team, accounts, clients }) => (
        <Section key={team.id} id={`aws-${team.id}`} title={lists.length > 1 ? `Accounts of ${team.name}` : 'Connected'}>
          {!accounts.ok ? (
            <ErrorState failure={accounts} />
          ) : accounts.data.length === 0 ? (
            <EmptyState title="No AWS account connected">
              {may(team, 'connections') ? 'Its number is enough to begin.' : 'An admin or owner of the team can connect one.'}
            </EmptyState>
          ) : (
            <ul className="space-y-4">
              {accounts.data.map((a) => (
                <AwsAccountCard
                  key={a.id}
                  account={a}
                  client={(a.client_id && clients.get(a.client_id)) || null}
                  canAdmin={may(team, 'connections')}
                />
              ))}
            </ul>
          )}
        </Section>
      ))}
    </div>
  )
}
