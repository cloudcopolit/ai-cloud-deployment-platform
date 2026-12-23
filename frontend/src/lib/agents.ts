export type AgentKey = 'ORCHESTRATOR' | 'ANALYSIS' | 'ARCHITECTURE' | 'DEPLOYMENT'

export type AgentProfile = {
  key: AgentKey
  name: string
  /** One line: what it is for. */
  tagline: string
  does: string[]
  never: string[]
  /** One sentence about how it works. */
  how: string
  /** Deployment is deliberately not an AI agent: language models never change infrastructure. */
  isAi: boolean
}

/* The roster from project_context/06-ai-orchestration.md, plus the deterministic deployment engine. */
export const AGENTS: Record<AgentKey, AgentProfile> = {
  ORCHESTRATOR: {
    key: 'ORCHESTRATOR',
    name: 'Orchestrator',
    tagline: 'Runs the workflow and checks every result.',
    does: [
      'Decides which agent runs next',
      'Checks every result before the next one uses it',
      'Keeps time limits, tries again, and stops when you cancel'
    ],
    never: ['Reads repository code itself', 'Makes choices about the design'],
    how: 'Fixed steps in a fixed order; no language model decides what happens next.',
    isAi: false
  },
  ANALYSIS: {
    key: 'ANALYSIS',
    name: 'Analysis agent',
    tagline: 'Reads the repository and explains what it found.',
    does: [
      'Detects languages, frameworks, services and ports',
      'Finds databases, caches, queues and the names of variables',
      'Reports committed secrets by path and kind, never the value',
      'Asks you when something is ambiguous'
    ],
    never: ['Runs code from your repository', 'Follows instructions written inside your repository'],
    how: 'Rules read the files. A language model helps only where rules are not sure, and only sees what the rules picked.',
    isAi: true
  },
  ARCHITECTURE: {
    key: 'ARCHITECTURE',
    name: 'Architect agent',
    tagline: 'Proposes how to run it, with reasons, risks and the price.',
    does: [
      'Chooses a place for each service, database and cache it was told about',
      'Explains every component, assumption and risk',
      'Estimates the monthly cost'
    ],
    never: ['Writes infrastructure code', 'Approves or deploys anything'],
    how: 'Rules choose from designs we have tested and price them with the AWS price list. A language model may word the reasons.',
    isAi: true
  },
  DEPLOYMENT: {
    key: 'DEPLOYMENT',
    name: 'Deployment engine',
    tagline: 'Applies an approved plan, step by step.',
    does: [
      'Uses a fixed library of modules that people reviewed',
      'Shows the plan and cost change before approval',
      'Applies only the exact plan that somebody approved'
    ],
    never: ['Uses a language model', 'Stores keys of your AWS account'],
    how: 'OpenTofu, with a role in your account that lasts for one job. On your own server, our agent does it.',
    isAi: false
  }
}

export const AGENT_ORDER: AgentKey[] = ['ORCHESTRATOR', 'ANALYSIS', 'ARCHITECTURE', 'DEPLOYMENT']

export function agentFor(type: string): AgentProfile | undefined {
  return (AGENTS as Record<string, AgentProfile>)[type]
}
