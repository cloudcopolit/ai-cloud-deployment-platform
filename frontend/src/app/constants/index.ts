import { FileText, GitBranch, KeyRound, Layers, Rocket, Scale, SearchCheck, Shield, Users } from 'lucide-react'

/* Only what works today. A feature gets a line here when customers can use it, not before. */

export const steps = [
  {
    step: '01',
    title: 'Connect GitHub',
    desc: 'Choose a repository, a branch and a commit.',
    icon: GitBranch
  },
  {
    step: '02',
    title: 'See what it needs',
    desc: 'CloudPilot reads the code: runtime, port, database and variables, with the file behind every finding.',
    icon: SearchCheck
  },
  {
    step: '03',
    title: 'Review the plan',
    desc: 'The exact changes in your AWS account and what they cost a month, before anything happens.',
    icon: Scale
  },
  {
    step: '04',
    title: 'Approve and deploy',
    desc: 'The image is built in your account and goes live over HTTPS. A version that does not start is rolled back.',
    icon: Rocket
  }
]

export const features = [
  {
    title: 'No Dockerfile needed',
    desc: 'CloudPilot writes one for Node.js, Python, Go, Java and Ruby applications, with pinned base images and a reason for every choice. Your own Dockerfile always wins.',
    icon: FileText
  },
  {
    title: 'Environments',
    desc: 'Development, staging and production, each with its own size, database, variables, domain and budget. Promote the same version from one to the next.',
    icon: Layers
  },
  {
    title: 'HTTPS from the first deployment',
    desc: 'Every environment gets a secure address of its own. Add your domain and the certificate is issued and renewed for free.',
    icon: Shield
  },
  {
    title: 'Secrets stay with you',
    desc: 'Secret values go straight to AWS Secrets Manager in your account. CloudPilot keeps their names and can never show the values.',
    icon: KeyRound
  }
]

export const controls = [
  {
    title: 'Your AWS account',
    desc: 'CloudPilot works through a role you create and can delete at any time. It never asks for AWS keys and cannot touch what it did not create.',
    icon: Shield
  },
  {
    title: 'You approve every change',
    desc: 'An admin approves one exact plan. If anything in the plan changes, the approval no longer counts.',
    icon: Users
  },
  {
    title: 'Nothing hidden',
    desc: 'The price is itemised, every action is in an audit trail, and you can take the infrastructure code with you.',
    icon: FileText
  }
]
