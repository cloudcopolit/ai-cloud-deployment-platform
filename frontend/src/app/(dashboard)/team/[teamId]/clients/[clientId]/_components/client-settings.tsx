'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { Field } from '@/components/app/field'
import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { ClientSchema, type Client } from '@/lib/api/schemas'
import { LANGUAGES, type Language } from '@/lib/text/language'
import { useChange } from '../../../_components/use-change'

export function ClientSettings({ client }: { client: Client }) {
  const router = useRouter()
  const [name, setName] = useState(client.name)
  const [language, setLanguage] = useState<Language>(client.report_language)
  const { busy, failure, change } = useChange()
  const path = `/clients/${client.id}`
  const changed = name.trim() !== client.name || language !== client.report_language

  return (
    <Panel title="Name and reports">
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          void change('PATCH', path, ClientSchema, { name, report_language: language })
        }}
      >
        <Field label="Name of the client" className="min-w-56 flex-1">
          {(control) => (
            <Input {...control} required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} />
          )}
        </Field>
        <Field label="Language of its reports" className="w-48">
          {(control) => (
            <Select {...control} value={language} onChange={(event) => setLanguage(event.target.value as Language)}>
              {(Object.keys(LANGUAGES) as Language[]).map((one) => (
                <option key={one} value={one} lang={one}>
                  {LANGUAGES[one].name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Button type="submit" disabled={busy || !changed}>
          Save
        </Button>
      </form>
      {failure ? <ErrorState failure={failure} /> : null}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4 text-sm text-muted-foreground">
        You no longer work for them?
        <ConfirmAction
          strength="ask"
          title={`Remove ${client.name}?`}
          consequences={
            <p>
              The client leaves the list, and its name is free again. It works only when no project, place or person belongs to it
              any more. Nothing that runs is touched.
            </p>
          }
          confirm="Remove the client"
          working="Removing…"
          onConfirm={async () => {
            const gone = await change('DELETE', path, z.unknown())
            if (gone === null) return 'Something still belongs to this client. The page says what to do.'
            router.push(`/team/${client.team_id}?tab=clients`)
          }}
        >
          <Button variant="outline" disabled={busy}>
            Remove the client…
          </Button>
        </ConfirmAction>
      </div>
    </Panel>
  )
}
