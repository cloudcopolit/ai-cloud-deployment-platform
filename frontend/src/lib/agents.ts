export type AgentKey =
  | 'ORCHESTRATOR'
  | 'ANALYSIS'
  | 'DOCKERFILE'
  | 'REPAIR'
  | 'ARCHITECTURE'
  | 'TERRAFORM'
  | 'REVIEW'
  | 'BUILD'
  | 'DEPLOYMENT'
  | 'SERVER'
  | 'DELIVERY'
  | 'WATCH'
  | 'ASSISTANT'

export type AgentProfile = {
  key: AgentKey
  name: string
  /** One line: what it is for. */
  tagline: string
  does: string[]
  never: string[]
  /** One sentence about how it works. */
  how: string
  /** Language models never change infrastructure: whoever writes or applies it is not one. */
  isAi: boolean
  /** What one piece of its work is called, for "12 analyses". */
  counts: [one: string, many: string]
}

/* Everybody who does a part of the work, in the order in which it is done. Each is code that runs today;
   what they did lately comes from the API (/overview/crew). */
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
    isAi: false,
    counts: ['run', 'runs']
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
    isAi: true,
    counts: ['analysis', 'analyses']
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
    never: ['Uses a part that we have not tested', 'Approves or deploys anything'],
    how: 'Rules choose from designs we have tested and price them with the AWS price list. A language model may word the reasons.',
    isAi: true,
    counts: ['design', 'designs']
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
    isAi: false,
    counts: ['deployment applied', 'deployments applied']
  },
  DOCKERFILE: {
    key: 'DOCKERFILE',
    name: 'Dockerfile writer',
    tagline: 'Writes a Dockerfile for a service that has none.',
    does: [
      'Knows Node.js, Python, Java, Go, Ruby, PHP, .NET, Rust and sites without a server',
      'Pins every base image to its digest and runs as a user without rights',
      'Shows the file with the reason for each line; you may use your own instead'
    ],
    never: ['Changes a Dockerfile of yours', 'Puts a secret into an image'],
    how: 'Templates that we build and start against real repositories. No language model writes the file.',
    isAi: false,
    counts: ['Dockerfile written', 'Dockerfiles written']
  },
  REPAIR: {
    key: 'REPAIR',
    name: 'Code fixer',
    tagline: 'Changes what works only on a developer’s machine.',
    does: [
      'Finds addresses such as “localhost” or a name of Docker Compose in the code',
      'Writes the change, and shows it line by line',
      'Opens a pull request with it, or gives you a patch'
    ],
    never: ['Merges anything', 'Changes a file when no rule fits for sure'],
    how: 'One rule for each language, and none of them is a language model. The code is read again for it and kept nowhere.',
    isAi: false,
    counts: ['pull request', 'pull requests']
  },
  TERRAFORM: {
    key: 'TERRAFORM',
    name: 'Terraform writer',
    tagline: 'Writes the infrastructure of a design as code.',
    does: [
      'Writes one readable folder: network, services, data, secrets, the public address',
      'Uses only the blocks this application needs, with its own values',
      'Gives you the code to read, download and run without CloudPilot'
    ],
    never: ['Lets a language model write infrastructure', 'Puts a password into the code'],
    how: 'The same design always gives the same code. Our tests plan it beside what CloudPilot applies, and both have to match.',
    isAi: false,
    counts: ['deployment written as code', 'deployments written as code']
  },
  REVIEW: {
    key: 'REVIEW',
    name: 'Plan reviewer',
    tagline: 'Checks every plan before a person sees it.',
    does: [
      'Stops what is open to the internet and should not be',
      'Compares the price with the budget of the environment',
      'Says what would be deleted, replaced or away for a while'
    ],
    never: ['Approves a plan', 'Lets a plan through that breaks a rule'],
    how: 'Fixed rules over the plan of OpenTofu, not over what somebody says about it.',
    isAi: false,
    counts: ['plan checked', 'plans checked']
  },
  BUILD: {
    key: 'BUILD',
    name: 'Image builder',
    tagline: 'Turns a commit into images, in your account.',
    does: [
      'Builds the images of all services from the exact commit',
      'Builds nothing twice: the same image goes from one environment to the next',
      'Looks for known holes in each image'
    ],
    never: ['Sends your code to a machine of ours to build it', 'Runs with rights in the rest of your account'],
    how: 'AWS CodeBuild with a role of its own. On your own server, the agent builds there.',
    isAi: false,
    counts: ['build', 'builds']
  },
  SERVER: {
    key: 'SERVER',
    name: 'Server agent',
    tagline: 'Does the same on a server of your own.',
    does: [
      'Starts the containers, the database and HTTPS on your VPS or in your building',
      'Checks the signature and the approval of each plan again, on the server',
      'Goes back when a release does not answer'
    ],
    never: ['Opens a port: it calls us, nobody calls it', 'Does what nobody approved'],
    how: 'One program that you install with one command. Its source is public.',
    isAi: false,
    counts: ['release on a server', 'releases on servers']
  },
  DELIVERY: {
    key: 'DELIVERY',
    name: 'Delivery',
    tagline: 'Follows your branches.',
    does: [
      'Starts a deployment when you push, after your own tests are green',
      'Makes a copy of the application for a pull request, and removes it afterwards',
      'Carries a release from development to production'
    ],
    never: ['Deploys to production without the approval you asked for'],
    how: 'Rules you set for each environment. Everything is off until you turn it on.',
    isAi: false,
    counts: ['deployment after a push', 'deployments after a push']
  },
  WATCH: {
    key: 'WATCH',
    name: 'Watch',
    tagline: 'Looks after what runs.',
    does: [
      'Opens your application from outside and looks at the numbers of AWS',
      'Tells you by e-mail, Slack or webhook when something is wrong, and when it is over',
      'Finds what is too large, too small, or runs at night for nobody'
    ],
    never: ['Changes anything by itself'],
    how: 'Checks and limits that you can change. It is off until you turn it on.',
    isAi: false,
    counts: ['alarm', 'alarms']
  },
  ASSISTANT: {
    key: 'ASSISTANT',
    name: 'Assistant',
    tagline: 'Finds out why something does not work.',
    does: [
      'Reads logs, numbers, deployments and the guide to answer you',
      'Shows the lines it means',
      'Proposes a fix as a plan, which waits for approval like any other'
    ],
    never: ['Approves or applies its own proposal', 'Reads logs where the team turned that off'],
    how: 'A language model with looks it may take and nothing it may change. Secrets are taken out before it reads.',
    isAi: true,
    counts: ['question of yours', 'questions of yours']
  }
}

/** By what somebody wants, not by how we built it. */
export const STAGES: { id: string; title: string; agents: AgentKey[] }[] = [
  { id: 'understand', title: 'Understand the code', agents: ['ORCHESTRATOR', 'ANALYSIS', 'DOCKERFILE', 'REPAIR'] },
  { id: 'design', title: 'Design and write the infrastructure', agents: ['ARCHITECTURE', 'TERRAFORM', 'REVIEW'] },
  { id: 'deliver', title: 'Build and deliver', agents: ['BUILD', 'DEPLOYMENT', 'SERVER', 'DELIVERY'] },
  { id: 'look-after', title: 'Look after what runs', agents: ['WATCH', 'ASSISTANT'] }
]

export function agentFor(type: string): AgentProfile | undefined {
  return (AGENTS as Record<string, AgentProfile>)[type]
}
