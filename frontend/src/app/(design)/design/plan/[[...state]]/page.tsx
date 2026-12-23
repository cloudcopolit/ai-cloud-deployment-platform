import { PlanView } from './view'

export const metadata = { title: 'Plan and approval (prototype)' }

export const generateStaticParams = () => ['', 'second', 'viewer', 'safe', 'approved', 'rejected'].map((state) => ({ state: state ? [state] : [] }))

export default async function Page({ params }: { params: Promise<{ state?: string[] }> }) {
  return <PlanView state={(await params).state?.[0] ?? ''} />
}
