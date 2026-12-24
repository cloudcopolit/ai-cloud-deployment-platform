import { CodeBlock } from '@/components/app/code-block'
import { DiffView } from '@/components/app/diff-view'
import { Section } from '@/components/app/section'
import { Boards, Charts, RollingNumbers } from './board-demos'
import {
  ButtonsAndConfirmations,
  Choices,
  Dangers,
  DecisionStates,
  FormDemo,
  Logs,
  SearchDemo,
  StatesDemo,
  Tables,
  Words
} from './demos'

export const metadata = { title: 'Components' }

const BEFORE = `FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM node:22-slim
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build /app .
EXPOSE 3000
CMD ["npm", "start"]`
const AFTER = `FROM node:24-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build && npm prune --omit=dev

FROM node:24-slim
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build --chown=node:node /app .
USER node
EXPOSE 3000
CMD ["node", "dist/server.js"]`

const SAMPLE = 'Removing the cache deletes every session stored in it. Il1 O0 — $1,148.60 a month.'
const FACES = [
  [
    'Rajdhani (today)',
    'var(--font-rajdhani)',
    'Narrow: this line is 11% shorter than in Plex. I and l are the same stroke, and digits differ in width.'
  ],
  [
    'IBM Plex Sans (proposed)',
    'var(--font-plex)',
    'I, l, 1, O and 0 differ; digits have one width; an Arabic face of the same family exists.'
  ],
  ['IBM Plex Mono (proposed for code)', 'var(--font-plex-mono)', 'Commits, addresses of resources, log lines.']
] as const

export default function ComponentsPage() {
  return (
    <div className="space-y-12">
      <header className="max-w-prose space-y-2">
        <h1 className="text-2xl font-semibold">Components</h1>
        <p className="text-base text-muted-foreground">
          One component for each job, shown in every state it can have. The rules for each are in the component specification.
        </p>
      </header>

      <Section id="type" title="Typefaces" aside="The same words at 14 px">
        <ul className="divide-y rounded-xl border">
          {FACES.map(([name, family, why]) => (
            <li key={name} className="grid gap-x-6 gap-y-1 p-4 md:grid-cols-[16rem_minmax(0,1fr)]">
              <div>
                <p className="text-sm font-medium">{name}</p>
                <p className="text-xs text-muted-foreground">{why}</p>
              </div>
              <p className="self-center text-sm" style={{ fontFamily: family }}>
                {SAMPLE}
              </p>
            </li>
          ))}
          <li className="grid gap-x-6 gap-y-1 p-4 md:grid-cols-[16rem_minmax(0,1fr)]">
            <div>
              <p className="text-sm font-medium">IBM Plex Sans Arabic</p>
              <p className="text-xs text-muted-foreground">For Arabic, when it comes; loaded only where Arabic letters are.</p>
            </div>
            <p lang="ar" dir="rtl" className="self-center text-sm">
              حذف الـ cache يمسح كل الجلسات المخزنة فيه. السعر الشهري <bdi>$148.60</bdi>.
            </p>
          </li>
        </ul>
      </Section>

      <ButtonsAndConfirmations />
      <Choices />
      <SearchDemo />
      <FormDemo />
      <Words />
      <StatesDemo />
      <Tables />
      <Dangers />
      <DecisionStates />
      <Boards />
      <RollingNumbers />
      <Charts />

      <Section id="code" title="Code and differences" aside="Read only; colored on the server">
        <div className="grid gap-4 xl:grid-cols-2">
          <CodeBlock title="Dockerfile" language="dockerfile" code={AFTER} />
          <DiffView title="Dockerfile" before={BEFORE} after={AFTER} />
        </div>
      </Section>

      <Logs />
    </div>
  )
}
