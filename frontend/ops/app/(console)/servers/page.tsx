import { PageHeader } from '@/components/app/page-header'
import { ErrorState } from '@/components/app/states'
import { ServersNow } from '~/components/servers-now'
import { get, type Schemas } from '~/lib/api'

export const metadata = { title: 'Servers' }

export default async function ServersPage() {
  const found = await get<Schemas['ServerRow'][]>('/servers')
  return (
    <>
      <PageHeader title="Servers" description="Customers’ own servers and the agent on them." />
      {found.ok ? <ServersNow initial={found.data} /> : <ErrorState failure={found} />}
    </>
  )
}
