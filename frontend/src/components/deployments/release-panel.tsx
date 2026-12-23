import { Panel } from '@/components/deployments/panel'
import type { DeployedService, Deployment } from '@/lib/api/schemas'
import { shortDigest } from '@/lib/deployments/helpers'
import { sizeText } from '@/lib/deployments/sizes'

function Part({ name, role, details }: { name: string; role: string; details: string[] }) {
  return (
    <li className="space-y-0.5 py-2.5 first:pt-0 last:pb-0">
      <p className="flex flex-wrap items-baseline gap-x-2 text-sm">
        <span className="font-mono">{name}</span>
        <span className="text-muted-foreground">{role}</span>
      </p>
      {details.map((line) => (
        <p key={line} className="text-xs break-words text-muted-foreground">
          {line}
        </p>
      ))}
    </li>
  )
}

function roleOf(service: DeployedService): string {
  if (service.path === null) return 'worker, no address'
  return service.path === '/' ? 'answers every address' : `answers ${service.path}`
}

function detailsOf(service: DeployedService): string[] {
  return [
    sizeText(service),
    service.command ? `Starts with: ${service.command}` : null,
    service.release_command ? `Before each release: ${service.release_command}` : null,
    service.image_uri ? `Image ${shortDigest(service.image_uri)}` : 'Not built yet'
  ].filter((line) => line !== null)
}

/** The parts of the application this release puts in place. */
export function ReleasePanel({ deployment: d }: { deployment: Deployment }) {
  if (!d.services.length && !d.site) return null
  return (
    <Panel title="What this release runs">
      <ul className="divide-y">
        {d.site ? (
          <Part
            name="site"
            role={d.services.some((s) => s.path === '/') ? 'static files' : 'static files, answer every other address'}
            details={[`Files ${d.site}`]}
          />
        ) : null}
        {d.services.map((service) => (
          <Part key={service.name} name={service.name} role={roleOf(service)} details={detailsOf(service)} />
        ))}
      </ul>
    </Panel>
  )
}
