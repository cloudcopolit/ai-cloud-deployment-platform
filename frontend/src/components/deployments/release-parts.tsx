import type { DeployedService, Deployment } from '@/lib/api/schemas'
import { shortDigest } from '@/lib/deployments/helpers'
import { sizeText } from '@/lib/deployments/sizes'
import type { Say } from '@/lib/text/say'
import { useText } from '#text'

function Part({ name, role, details }: { name: string; role: string; details: string[] }) {
  return (
    <li className="space-y-0.5 px-4 py-2.5">
      <p className="flex flex-wrap items-baseline gap-x-2 text-sm">
        <span className="font-medium">{name}</span>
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

function roleOf(service: DeployedService, t: Say): string {
  if (service.path === null) return t('no address of its own')
  return service.path === '/' ? t('answers every address') : t('answers {path}', { path: service.path })
}

function detailsOf(service: DeployedService, t: Say): string[] {
  return [
    sizeText(service, t),
    service.command ? t('Starts with: {command}', { command: service.command }) : null,
    service.release_command ? t('Before each release: {command}', { command: service.release_command }) : null,
    service.image_uri ? t('Image {digest}', { digest: shortDigest(service.image_uri) }) : t('Not built yet')
  ].filter((line) => line !== null)
}

/** The parts of the application a release puts in place. */
export function ReleaseParts({ deployment: d }: { deployment: Deployment }) {
  const t = useText()
  if (!d.services.length && !d.site) return <p className="text-sm text-muted-foreground">{t('Known after the plan.')}</p>
  return (
    <ul className="divide-y rounded-xl border">
      {d.site ? (
        <Part
          name={t('site')}
          role={d.services.some((s) => s.path === '/') ? t('static files') : t('static files, answer every other address')}
          details={[t('Files {folder}', { folder: d.site })]}
        />
      ) : null}
      {d.services.map((service) => (
        <Part key={service.name} name={service.name} role={roleOf(service, t)} details={detailsOf(service, t)} />
      ))}
    </ul>
  )
}
