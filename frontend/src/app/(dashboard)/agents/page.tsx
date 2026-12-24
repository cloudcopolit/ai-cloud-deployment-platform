import { Suspense } from 'react'

import { AgentCard } from '@/components/agents/agent-avatar'
import { PageHeader } from '@/components/app/page-header'
import { Section } from '@/components/app/section'
import { Time } from '@/components/app/time'
import { AGENTS, STAGES, type AgentKey } from '@/lib/agents'
import { CrewMemberSchema, type CrewMember } from '@/lib/api/schemas'
import { apiGet } from '@/lib/api/server'

export const metadata = { title: 'Agents' }

function Lately({ agent, member }: { agent: AgentKey; member: CrewMember | undefined }) {
  if (!member) return null
  const [one, many] = AGENTS[agent].counts
  return (
    <p className="border-t pt-3">
      {member.working ? <span className="font-medium text-info">Working now. </span> : null}
      {member.done ? (
        <>
          <span className="font-semibold tabular-nums">{member.done}</span> {member.done === 1 ? one : many} in the last 30 days
          {member.last_at ? (
            <span className="text-muted-foreground">
              , last <Time at={member.last_at} />
            </span>
          ) : null}
        </>
      ) : member.working ? null : (
        <span className="text-muted-foreground">No work in the last 30 days</span>
      )}
    </p>
  )
}

function Crew({ members }: { members: CrewMember[] }) {
  return STAGES.map((stage) => (
    <Section key={stage.id} id={stage.id} title={stage.title}>
      <ul className="grid gap-4 md:grid-cols-2 wide:grid-cols-3">
        {stage.agents.map((key) => {
          const member = members.find((m) => m.key === key)
          return (
            <li key={key} className="rounded-xl border bg-card p-4 sm:p-5">
              <AgentCard agent={AGENTS[key]} working={member?.working}>
                <Lately agent={key} member={member} />
              </AgentCard>
            </li>
          )
        })}
      </ul>
    </Section>
  ))
}

async function CrewAtWork() {
  const members = await apiGet('/overview/crew', CrewMemberSchema.array())
  // the page says who they are even when the numbers are missing
  return <Crew members={members.ok ? members.data : []} />
}

export default function AgentsPage() {
  return (
    <>
      <PageHeader
        title="Agents"
        description="Who does what in CloudPilot, what each of them never does, and what they did for you."
      />
      <Suspense fallback={<Crew members={[]} />}>
        <CrewAtWork />
      </Suspense>
      <Section id="models" title="Language models">
        <p className="max-w-prose text-sm text-muted-foreground">
          Fixed rules do most of the work. Three may ask a language model: the Analysis agent and the Architect agent get the
          lines the rules picked, and the Assistant gets what its looks found, never a secret. No model writes infrastructure,
          approves a plan or touches your cloud. Which providers we use is in the privacy policy.
        </p>
      </Section>
    </>
  )
}
