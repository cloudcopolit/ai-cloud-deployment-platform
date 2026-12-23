import { EnvironmentView } from './view'

export const metadata = { title: 'Environment (prototype)' }

export const generateStaticParams = () => ['', 'failing', 'loading', 'new'].map((state) => ({ state: state ? [state] : [] }))

export default async function Page({ params }: { params: Promise<{ state?: string[] }> }) {
  return <EnvironmentView state={(await params).state?.[0] ?? ''} />
}
