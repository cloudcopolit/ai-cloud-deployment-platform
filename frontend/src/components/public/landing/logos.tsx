import type { Plain } from '@/lib/text/say'
import { classes } from '@/lib/classes'

/* Logos of others, in their own colours (public/logos/stack/NOTICE.md). They say what CloudPilot
   works with. */

const NAMES = {
  angular: 'Angular', ansible: 'Ansible', astro: 'Astro', aws: 'AWS', django: 'Django', docker: 'Docker', dotnet: '.NET',
  express: 'Express', fastapi: 'FastAPI', fastify: 'Fastify', flask: 'Flask', github: 'GitHub', gitlab: 'GitLab', go: 'Go',
  grafana: 'Grafana', helm: 'Helm', jenkins: 'Jenkins', kafka: 'Kafka', kubernetes: 'Kubernetes', laravel: 'Laravel',
  linux: 'Linux', mcp: 'MCP', mysql: 'MySQL', nestjs: 'NestJS', nextjs: 'Next.js', nginx: 'Nginx', nuxt: 'Nuxt',
  opentofu: 'OpenTofu', php: 'PHP', postgresql: 'PostgreSQL', prometheus: 'Prometheus', quarkus: 'Quarkus', rails: 'Rails',
  react: 'React', redis: 'Redis', remix: 'Remix', rust: 'Rust', spring: 'Spring Boot', svelte: 'SvelteKit', symfony: 'Symfony',
  terraform: 'Terraform', vue: 'Vue'
} as const // prettier-ignore

export type LogoName = keyof typeof NAMES

export const nameOf = (logo: LogoName): string => NAMES[logo]

/** Frameworks and languages that run with a Dockerfile and without one. */
export const WITHOUT_DOCKERFILE: LogoName[] = [
  'nextjs', 'nuxt', 'remix', 'astro', 'svelte', 'angular', 'vue', 'react', 'express', 'fastify', 'nestjs', 'django', 'flask',
  'fastapi', 'laravel', 'symfony', 'rails', 'spring', 'quarkus', 'dotnet', 'go', 'rust', 'php'
] // prettier-ignore

export const STACK: LogoName[] = [
  ...WITHOUT_DOCKERFILE, 'docker', 'postgresql', 'mysql', 'redis', 'kafka', 'github', 'gitlab', 'opentofu'
] // prettier-ignore

/** What a person does not have to set up, and what stands in its place. */
export const SKIPPED: { tools: LogoName[]; instead: Plain }[] = [
  { tools: ['terraform'], instead: 'The code is written for you, to read and to keep' },
  { tools: ['kubernetes', 'helm'], instead: 'Containers run on Fargate, with no cluster to look after' },
  { tools: ['jenkins'], instead: 'A push builds the next release and plans it' },
  { tools: ['ansible'], instead: 'On AWS there is no server to configure' },
  { tools: ['nginx'], instead: 'HTTPS and routing come with the first release' },
  { tools: ['prometheus', 'grafana'], instead: 'Logs and metrics are on the page of your app' }
]

/** Decorative: the name always stands beside it. */
export function StackLogo({ name, className }: { name: LogoName | 'cloudpilot'; className?: string }) {
  return (
    // eslint-disable-next-line @next/next/no-img-element -- small drawings; there is nothing to make smaller
    <img
      src={name === 'cloudpilot' ? '/logos/logo-icon.svg' : `/logos/stack/${name}.svg`}
      alt=""
      width={28}
      height={28}
      loading="lazy"
      decoding="async"
      className={classes('size-7 shrink-0 object-contain', className)}
    />
  )
}
