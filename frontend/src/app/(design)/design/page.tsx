import Link from 'next/link'

const PAGES = [
  ['/design/overview', 'Overview', 'What is healthy, what needs attention, what waits for your decision'],
  ['/design/plan', 'Plan and approval', 'What a release removes, replaces, opens and costs, and who decides'],
  ['/design/environment', 'Environment', 'Health, release, price, alerts and history of one environment'],
  ['/design/components', 'Components', 'Every shared component in its states']
] as const

export default function DesignIndex() {
  return (
    <div className="max-w-2xl space-y-6">
      <div className="space-y-2">
        <h1 className="text-2xl font-semibold">Prototype of the design</h1>
        <p className="text-base text-muted-foreground">
          Three pages and the components they are made of. The data is invented and passes the checks the application uses for
          real answers. Nothing here talks to an API.
        </p>
      </div>
      <ul className="divide-y rounded-xl border">
        {PAGES.map(([href, title, text]) => (
          <li key={href}>
            <Link href={href} className="block space-y-0.5 px-4 py-3 hover:bg-muted">
              <span className="block font-medium">{title}</span>
              <span className="block text-sm text-muted-foreground">{text}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}
