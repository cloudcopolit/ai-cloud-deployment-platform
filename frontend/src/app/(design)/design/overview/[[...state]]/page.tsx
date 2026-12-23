import { OverviewView } from './view'

export const metadata = { title: 'Overview (prototype)' }

export const generateStaticParams = () => ['', 'calm', 'loading', 'empty', 'error'].map((state) => ({ state: state ? [state] : [] }))

export default async function Page({ params }: { params: Promise<{ state?: string[] }> }) {
  return <OverviewView state={(await params).state?.[0] ?? ''} />
}
