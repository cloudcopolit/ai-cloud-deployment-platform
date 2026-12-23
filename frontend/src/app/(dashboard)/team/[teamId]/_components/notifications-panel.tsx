import { useState } from 'react'
import { Mail, MessageSquare, Webhook } from 'lucide-react'
import { z } from 'zod'

import { ConfirmAction } from '@/components/app/confirm-action'
import { CopyOnce } from '@/components/app/copy-once'
import { DataTable } from '@/components/app/data-table'
import { CheckboxField, Field } from '@/components/app/field'
import { Section } from '@/components/app/section'
import { ErrorState, Notice } from '@/components/app/states'
import { Time } from '@/components/app/time'
import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import {
  ChannelCreatedSchema,
  SlackStartSchema,
  TOPICS,
  type Channel,
  type Channels,
  type Project,
  type Team,
  type Topic
} from '@/lib/api/schemas'
import { may } from '@/lib/permissions'
import { useChange } from './use-change'

const TOPIC: Record<Topic, { title: string; text: string }> = {
  alerts: { title: 'Alerts', text: 'Something is wrong with an application, and when it is over.' },
  approvals: { title: 'Plans that wait', text: 'Somebody has to approve or reject.' },
  failures: { title: 'Deployments that did not work', text: 'And plans that break a rule.' },
  releases: { title: 'Deployments that worked', text: 'Every new version, and everything that was destroyed.' },
  billing: { title: 'Invoices and budgets', text: 'A new invoice, one that is late, and AWS costs near your budget.' }
}
const KIND = {
  EMAIL: { label: 'E-mail to me', Icon: Mail, sign: 'E-mail' },
  SLACK: { label: 'A Slack channel', Icon: MessageSquare, sign: 'Slack' },
  WEBHOOK: { label: 'A webhook', Icon: Webhook, sign: 'Webhook' }
}

function Topics({
  value,
  disabled,
  mail = false,
  onChange
}: {
  value: Topic[]
  disabled?: boolean
  /** a mail to one person: who may pay gets the invoices anyway, and nobody else does */
  mail?: boolean
  onChange: (topics: Topic[]) => void
}) {
  return (
    <fieldset className="space-y-2" disabled={disabled}>
      <legend className="mb-1.5 text-sm font-medium">About what</legend>
      {TOPICS.filter((topic) => !mail || topic !== 'billing').map((topic) => (
        <CheckboxField
          key={topic}
          checked={value.includes(topic)}
          onChange={(event) => onChange(TOPICS.filter((one) => (one === topic ? event.target.checked : value.includes(one))))}
        >
          {TOPIC[topic].title}
          <span className="block text-xs text-muted-foreground">{TOPIC[topic].text}</span>
        </CheckboxField>
      ))}
    </fieldset>
  )
}

function Add({ team, projects, available }: { team: Team; projects: Project[]; available: Channels['available'] }) {
  const { busy, failure, change } = useChange()
  const connects = may(team, 'connections')
  const kinds = available.filter((kind) => kind === 'EMAIL' || connects)
  const [kind, setKind] = useState(kinds[0])
  const [project, setProject] = useState('')
  const [topics, setTopics] = useState<Topic[]>(['alerts', 'approvals', 'failures'])
  const [url, setUrl] = useState('')
  const [key, setKey] = useState<string | null>(null)

  if (!kind)
    return (
      <Panel title="Tell somebody">
        <p className="text-sm text-muted-foreground">
          {available.length
            ? 'An admin or owner of the team connects Slack and webhooks.'
            : 'This installation of CloudPilot sends no messages yet. Alerts are on the page of each environment.'}
        </p>
      </Panel>
    )

  async function add(event: React.FormEvent) {
    event.preventDefault()
    const about = { topics, project_id: project || null }
    if (kind === 'SLACK') {
      const start = await change('POST', `/teams/${team.id}/slack`, SlackStartSchema, about)
      // Slack asks which channel, and sends the browser back to this tab
      if (start) window.location.assign(start.url)
      return
    }
    const made = await change('POST', `/teams/${team.id}/channels`, ChannelCreatedSchema, {
      kind,
      ...about,
      ...(kind === 'WEBHOOK' ? { url: url.trim() } : {})
    })
    if (!made) return
    setKey(made.signing_key)
    setUrl('')
  }

  return (
    <Panel title="Tell somebody">
      <form onSubmit={(event) => void add(event)} className="space-y-4">
        <Field label="Where">
          {(control) => (
            <Select {...control} value={kind} onChange={(event) => setKind(event.target.value as typeof kind)}>
              {kinds.map((one) => (
                <option key={one} value={one}>
                  {KIND[one].label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {kind === 'WEBHOOK' ? (
          <Field label="Address" hint="We send JSON there and sign it, so that you can check that it came from us.">
            {(control) => (
              <Input
                {...control}
                required
                type="url"
                className="font-mono"
                placeholder="https://example.com/cloudpilot"
                autoComplete="off"
                value={url}
                onChange={(event) => setUrl(event.target.value)}
              />
            )}
          </Field>
        ) : null}
        <Field label="Which project">
          {(control) => (
            <Select {...control} value={project} onChange={(event) => setProject(event.target.value)}>
              <option value="">All of them</option>
              {projects.map((one) => (
                <option key={one.id} value={one.id}>
                  {one.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Topics value={topics} mail={kind === 'EMAIL'} onChange={setTopics} />
        <Button type="submit" className="w-full" disabled={busy || !topics.length}>
          {kind === 'SLACK' ? 'Choose the channel in Slack' : 'Add'}
        </Button>
      </form>
      {failure ? <ErrorState failure={failure} /> : null}
      {key ? (
        <CopyOnce label="Signing key" value={key}>
          The key that signs our messages (HMAC-SHA256, in the header X-CloudPilot-Signature). It is shown only now.
        </CopyOnce>
      ) : null}
    </Panel>
  )
}

/** Who is told about what, and whether it arrives. */
export function NotificationsPanel({
  team,
  myId,
  projects,
  data
}: {
  team: Team
  myId: string
  projects: Project[]
  data: Channels
}) {
  const { busy, failure, change } = useChange()
  const [tested, setTested] = useState<string>()
  const connects = may(team, 'connections')
  const mine = (channel: Channel) => connects || channel.user_id === myId
  return (
    <div className="grid gap-x-10 gap-y-8 wide:grid-cols-[minmax(0,1fr)_24rem]">
      <Section id="channels" title="Who is told">
        {failure ? <ErrorState failure={failure} /> : null}
        <DataTable
          caption="Where messages go"
          rows={data.channels}
          rowKey={(channel) => channel.id}
          wide
          empty={
            <Notice title="Nobody is told yet">
              Add your own e-mail address or a channel of your team. What is watched, you choose on the page of each environment,
              under “Alerts”.
            </Notice>
          }
          columns={[
            {
              id: 'where',
              header: 'Where',
              lead: true,
              cell: (channel) => {
                const { Icon, sign } = KIND[channel.kind]
                return (
                  <span className="flex gap-2">
                    <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                    <span className="min-w-0">
                      <span className="block font-medium break-words">{channel.name}</span>
                      <span className="block text-xs text-muted-foreground">{sign}</span>
                    </span>
                  </span>
                )
              }
            },
            {
              id: 'about',
              header: 'About',
              cell: (channel) => (
                <>
                  {channel.topics.map((topic) => TOPIC[topic].title).join(', ')}
                  <span className="block text-xs text-muted-foreground">
                    {channel.project_id
                      ? `only ${projects.find((one) => one.id === channel.project_id)?.name ?? 'one project'}`
                      : 'all projects'}
                  </span>
                </>
              )
            },
            {
              id: 'last',
              header: 'Last message',
              cell: (channel) =>
                channel.last_error ? (
                  <span className="text-destructive">{channel.last_error}</span>
                ) : channel.last_sent_at ? (
                  <Time at={channel.last_sent_at} />
                ) : (
                  <span className="text-muted-foreground">None yet</span>
                )
            },
            {
              id: 'actions',
              header: 'Change it',
              align: 'end',
              cell: (channel) =>
                mine(channel) ? (
                  <span className="inline-flex flex-wrap justify-end gap-1.5">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={busy}
                      onClick={async () => {
                        setTested(undefined)
                        if ((await change('POST', `/channels/${channel.id}/test`, z.unknown())) !== null) setTested(channel.name)
                      }}
                    >
                      Send a test<span className="sr-only"> to {channel.name}</span>
                    </Button>
                    <ConfirmAction
                      strength="ask"
                      title={`Stop telling ${channel.name}?`}
                      consequences={
                        <p>
                          Nothing is sent there any more. We forget its address, so connecting it again starts from the beginning.
                        </p>
                      }
                      cancel="Keep it"
                      confirm="Remove"
                      working="Removing…"
                      onConfirm={async () => {
                        const gone = await change('DELETE', `/channels/${channel.id}`, z.unknown())
                        if (gone === null) return 'It did not work. The page says why.'
                      }}
                    >
                      <Button variant="outline" size="sm" disabled={busy}>
                        Remove…<span className="sr-only"> {channel.name}</span>
                      </Button>
                    </ConfirmAction>
                  </span>
                ) : null
            }
          ]}
        />
        <p role="status" className="text-sm empty:hidden">
          {tested ? `A test is on its way to ${tested}.` : ''}
        </p>
      </Section>
      <Add team={team} projects={projects} available={data.available} />
    </div>
  )
}
