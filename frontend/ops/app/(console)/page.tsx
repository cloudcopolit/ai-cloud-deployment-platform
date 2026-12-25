import { ErrorState } from '@/components/app/states'
import { OverviewNow } from '~/components/overview-now'
import { get, type Schemas } from '~/lib/api'

export default async function OverviewPage() {
  const found = await get<Schemas['Overview']>('/overview')
  return found.ok ? <OverviewNow initial={found.data} /> : <ErrorState failure={found} />
}
