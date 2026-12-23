import { Download } from 'lucide-react'

import { CopyButton } from '@/components/app/copy-button'
import { Disclosure } from '@/components/app/disclosure'
import { Button } from '@/components/ui/button'
import type { GeneratedDockerfile } from '@/lib/api/schemas'

const STATUS_LABEL = {
  detected: 'Found in the repository',
  inferred: 'Worked out from the code',
  default: 'Our default',
  answered: 'Your answer'
} as const

function FileBlock({ name, content }: { name: string; content: string }) {
  return (
    <figure className="overflow-hidden rounded-xl border">
      <figcaption className="flex items-center justify-between gap-2 border-b bg-muted ps-3.5 pe-1.5">
        <span className="font-mono text-xs text-muted-foreground">{name}</span>
        <span className="flex gap-1">
          <CopyButton text={content} what={name} />
          <Button asChild variant="ghost" size="icon-sm">
            <a
              download={name}
              href={`data:text/plain;charset=utf-8,${encodeURIComponent(content)}`}
              aria-label={`Download ${name}`}
              title={`Download ${name}`}
            >
              <Download aria-hidden />
            </a>
          </Button>
        </span>
      </figcaption>
      <pre tabIndex={0} dir="ltr" aria-label={name} className="max-h-96 overflow-auto p-3.5 font-mono text-[0.8125rem] leading-5">
        {content}
      </pre>
    </figure>
  )
}

function Decisions({ item }: { item: GeneratedDockerfile }) {
  return (
    <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
      {item.facts.map((fact) => {
        const source = fact.evidence[0]
        return (
          <div key={fact.name}>
            <dt className="text-xs text-muted-foreground">{fact.name}</dt>
            <dd>
              <span className="font-mono text-[0.8125rem] break-all">{fact.value}</span>
              <span className="block text-xs text-muted-foreground">
                {STATUS_LABEL[fact.status]}
                {source ? `: ${source.file_path}${source.line_start ? `:${source.line_start}` : ''}` : ''}
                {fact.note ? `. ${fact.note}` : ''}
              </span>
            </dd>
          </div>
        )
      })}
    </dl>
  )
}

/** Dockerfiles CloudPilot wrote for services that have none, with the reason for every choice. */
export function DockerfilesView({ items }: { items: GeneratedDockerfile[] }) {
  return (
    <ul className="divide-y rounded-xl border">
      {items.map((item) => (
        <li key={item.service} className="px-4 py-2">
          <Disclosure
            title={item.service}
            count={<span className="font-mono text-xs">{item.path}</span>}
            open={items.length === 1}
          >
            <div className="space-y-4 pt-2">
              <Decisions item={item} />
              {item.assumptions.length ? (
                <div className="text-sm">
                  <p className="font-medium">Assumptions to check</p>
                  <ul className="mt-1 list-disc space-y-1 ps-5 text-muted-foreground">
                    {item.assumptions.map((text) => (
                      <li key={text}>{text}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {item.release_command ? (
                <p className="text-sm">
                  Before each release: <code className="font-mono text-[0.8125rem]">{item.release_command}</code>
                </p>
              ) : null}
              <FileBlock name="Dockerfile" content={item.dockerfile} />
              <FileBlock name=".dockerignore" content={item.dockerignore} />
            </div>
          </Disclosure>
        </li>
      ))}
    </ul>
  )
}
