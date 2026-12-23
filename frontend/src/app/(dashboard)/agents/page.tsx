import { AgentCard } from '@/components/agents/agent-avatar'
import { PageHeader } from '@/components/app/page-header'
import { Section } from '@/components/app/section'
import { AGENT_ORDER, AGENTS } from '@/lib/agents'

export const metadata = { title: 'Agents' }

const WAY = [
  { title: 'You connect a repository', text: 'and choose a branch and a commit.' },
  { title: 'The Analysis agent reads it', text: 'and says what it needs to run, with the line behind each finding.' },
  { title: 'The Architect agent designs', text: 'and gives a reason and a price for every part.' },
  { title: 'You approve one exact plan', text: 'or reject it. If anything in it changes, the approval is void.' },
  { title: 'The Deployment engine applies it', text: 'and opens the application like a visitor to see that it answers.' }
]

export default function AgentsPage() {
  return (
    <>
      <PageHeader title="Agents" description="Who does what in CloudPilot, and what each of them never does." />
      <Section id="way" title="From code to a running application">
        <ol className="grid gap-x-6 gap-y-5 sm:grid-cols-2 lg:grid-cols-5">
          {WAY.map((step, i) => (
            <li key={step.title} className="border-t-2 border-foreground pt-3 text-sm">
              <span className="text-muted-foreground tabular-nums">{i + 1}</span>
              <h3 className="font-semibold">{step.title}</h3>
              <p className="text-muted-foreground">{step.text}</p>
            </li>
          ))}
        </ol>
      </Section>
      <Section id="crew" title="The crew">
        <ul className="grid gap-4 md:grid-cols-2">
          {AGENT_ORDER.map((key) => (
            <li key={key} className="rounded-xl border bg-card p-4 sm:p-5">
              <AgentCard agent={AGENTS[key]} />
            </li>
          ))}
        </ul>
      </Section>
      <Section id="models" title="Language models">
        <p className="max-w-prose text-sm text-muted-foreground">
          Fixed rules do most of the work. Where they are not sure, an agent may ask a language model: it gets the lines the rules
          picked, never a secret and never the right to change anything. No model approves a plan or touches your cloud. Which
          providers we use is in the privacy policy.
        </p>
      </Section>
    </>
  )
}
