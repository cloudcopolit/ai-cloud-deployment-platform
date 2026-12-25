'use client'

import Link from '@/components/app/link'
import { useState } from 'react'
import { z } from 'zod'

import { Section } from '@/components/app/section'
import { EmptyState, ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import type { Client, ClientPlace, Project } from '@/lib/api/schemas'
import { useChange } from '../../../_components/use-change'

type Thing = { id: string; name: string; text: string; href: string; path: string; mine: boolean; taken: boolean }

const placeOf = (place: ClientPlace) =>
  place.kind === 'aws'
    ? { name: `AWS account ${place.name}`, href: '/aws', path: `/aws-accounts/${place.id}` }
    : { name: place.name, href: '/servers', path: `/servers/${place.id}` }

/** Projects and places of a client, and a way to give it more or take one back. */
export function ClientThings({
  client,
  projects,
  places,
  changes,
  connects
}: {
  client: Client
  projects: Project[]
  places: (ClientPlace & { client_id: string | null })[]
  changes: boolean
  connects: boolean
}) {
  const of = (client_id: string | null) => ({
    mine: client_id === client.id,
    taken: client_id !== null && client_id !== client.id
  })
  return (
    <>
      <Things
        id="projects"
        title="Projects"
        empty="No project belongs to this client yet."
        ask="A project"
        may={changes}
        clientId={client.id}
        things={projects.map((p) => ({
          id: p.id,
          name: p.name,
          text: p.environments.map((e) => e.name).join(', ') || 'no environment yet',
          href: `/projects/${p.id}`,
          path: `/projects/${p.id}`,
          ...of(p.client_id)
        }))}
      />
      <Things
        id="places"
        title="Where its projects run"
        empty="No AWS account or server belongs to this client. Its projects can use those that belong to nobody."
        ask="An AWS account or server"
        may={connects}
        clientId={client.id}
        things={places.map((place) => ({
          id: place.id,
          text: 'Only projects of this client may run there.',
          ...placeOf(place),
          ...of(place.client_id)
        }))}
      />
    </>
  )
}

function Things({
  id,
  title,
  empty,
  ask,
  may,
  clientId,
  things
}: {
  id: string
  title: string
  empty: string
  ask: string
  may: boolean
  clientId: string
  things: Thing[]
}) {
  const [chosen, setChosen] = useState('')
  const { busy, failure, change } = useChange()
  const mine = things.filter((thing) => thing.mine)
  const free = things.filter((thing) => !thing.mine)

  async function give(event: React.FormEvent) {
    event.preventDefault()
    const thing = things.find((one) => one.id === chosen)
    if (thing && (await change('PATCH', thing.path, z.unknown(), { client_id: clientId })) !== null) setChosen('')
  }

  return (
    <Section id={id} title={title}>
      {mine.length ? (
        <ul className="divide-y rounded-xl border">
          {mine.map((thing) => (
            <li key={thing.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
              <div className="min-w-0 flex-1 basis-60">
                <Link href={thing.href} className="font-medium break-words underline-offset-4 hover:underline">
                  <bdi>{thing.name}</bdi>
                </Link>
                <p className="text-sm text-muted-foreground">{thing.text}</p>
              </div>
              {may ? (
                <Button
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => void change('PATCH', thing.path, z.unknown(), { client_id: null })}
                >
                  Take back<span className="sr-only"> {thing.name}</span>
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState title={empty} />
      )}
      {may && free.length ? (
        <form onSubmit={(event) => void give(event)} className="flex flex-wrap items-center gap-3">
          <Select
            aria-label={`${ask} for this client`}
            className="w-72 max-w-full"
            required
            value={chosen}
            onChange={(event) => setChosen(event.target.value)}
          >
            <option value="">{ask}…</option>
            {free.map((thing) => (
              <option key={thing.id} value={thing.id}>
                {thing.name}
                {thing.taken ? ' (of another client)' : ''}
              </option>
            ))}
          </Select>
          <Button type="submit" variant="outline" disabled={busy || !chosen}>
            Give to this client
          </Button>
        </form>
      ) : null}
      {failure ? <ErrorState failure={failure} /> : null}
    </Section>
  )
}
