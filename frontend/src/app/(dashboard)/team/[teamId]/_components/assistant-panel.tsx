import { Option } from '@/components/app/field'
import { ErrorState } from '@/components/app/states'
import { Panel } from '@/components/deployments/panel'
import { TeamSchema, type Team } from '@/lib/api/schemas'
import { may } from '@/lib/permissions'
import { useChange } from './use-change'

const FACTS = [
  [
    'What it reads',
    'What the person who asks can see: settings, deployments, alerts, metrics and the guide. Never the values of variables.'
  ],
  ['Log lines', 'Only of environments where you allow it, in their settings. They can hold data of your visitors.'],
  ['Where it goes', 'The question and what it looked at go to a language model of another company. The privacy policy names it.'],
  ['What it can do', 'Nothing by itself. A suggestion becomes a plan, and somebody approves it like every other one.'],
  ['How long it stays', 'Only the person who asked sees a conversation. It is deleted after 30 days, or when they delete it.']
]

/** Whether this team uses the assistant. Somebody decides it, because data leaves CloudPilot. */
export function AssistantPanel({ team }: { team: Team }) {
  const { busy, failure, change } = useChange()
  const manages = may(team, 'members')
  return (
    <Panel
      title="Assistant"
      description="Members ask what is wrong, why a deployment failed or how something works, and get an answer with the places it comes from."
    >
      <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-[10rem_minmax(0,1fr)]">
        {FACTS.map(([name, text]) => (
          <div key={name} className="contents">
            <dt className="font-medium">{name}</dt>
            <dd className="max-w-prose text-muted-foreground max-sm:-mt-2">{text}</dd>
          </div>
        ))}
      </dl>
      <Option
        title={`Members of ${team.name} may ask the assistant`}
        text={manages ? 'You can switch it off again at any time.' : 'An admin or owner decides this.'}
        checked={team.assistant}
        disabled={!manages || busy}
        onChange={(assistant) => void change('PATCH', `/teams/${team.id}`, TeamSchema, { assistant })}
      />
      {failure ? <ErrorState failure={failure} /> : null}
    </Panel>
  )
}
