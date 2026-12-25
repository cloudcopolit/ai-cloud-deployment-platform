import Link from '@/components/app/link'

import { Select } from '@/components/ui/select'
import type { Places } from '@/lib/places'

export function PlaceSelect({
  id,
  value,
  places,
  empty,
  disabled = false,
  onChange
}: {
  id: string
  value: string
  places: Places
  /** text of "nothing chosen", when that is possible */
  empty?: string
  disabled?: boolean
  onChange: (value: string) => void
}) {
  return (
    <Select id={id} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)}>
      {empty ? <option value="">{empty}</option> : null}
      {places.accounts.length ? (
        <optgroup label="AWS accounts">
          {places.accounts.map((a) => (
            <option key={a.id} value={`aws:${a.id}`}>
              AWS {a.aws_account_id} · {a.default_region}
            </option>
          ))}
        </optgroup>
      ) : null}
      {places.servers.length ? (
        <optgroup label="Your servers">
          {places.servers.map((s) => (
            <option key={s.id} value={`server:${s.id}`}>
              {s.name} · {s.address ?? 'no address'}
            </option>
          ))}
        </optgroup>
      ) : null}
    </Select>
  )
}

/** The two ways to get a place to deploy to. */
export function ConnectLinks() {
  return (
    <>
      <Link href="/aws" className="underline underline-offset-4">
        Connect your AWS account
      </Link>{' '}
      or{' '}
      <Link href="/servers" className="underline underline-offset-4">
        add your own server
      </Link>
    </>
  )
}
