import { CopyOnce } from '@/components/app/copy-once'
import { Time } from '@/components/app/time'
import type { InstallCommand } from '@/lib/api/schemas'

export function CommandToRun({ made }: { made: InstallCommand }) {
  return (
    <CopyOnce label="Install command" value={made.command}>
      Run this on <strong className="font-medium">{made.server.name}</strong> as a user who may use sudo. It works until{' '}
      <Time at={made.expires_at} show="exact" /> and is shown only now.{' '}
      {made.command === made.by_hand
        ? 'This installation does not publish the agent yet: build it from the folder go/ first and copy it to the server.'
        : 'It downloads the agent, compares its fingerprint, and starts it as a service.'}
    </CopyOnce>
  )
}
