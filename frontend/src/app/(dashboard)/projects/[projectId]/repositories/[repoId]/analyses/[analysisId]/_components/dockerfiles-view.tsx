'use client'

import { useState } from 'react'
import { Check, Copy, Download } from 'lucide-react'

import { Button } from '@/components/ui/button'
import type { GeneratedDockerfile } from '@/lib/api/schemas'

const STATUS_LABEL = {
  detected: 'Found in the repository',
  inferred: 'Worked out from the code',
  default: 'CloudPilot default',
  answered: 'Your answer'
} as const

function FileBlock({ name, content }: { name: string; content: string }) {
  const [copied, setCopied] = useState(false)

  async function copy() {
    try {
      await navigator.clipboard.writeText(content)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      // Clipboard access can be denied; the text stays selectable.
    }
  }

  return (
    <figure className="overflow-hidden rounded-lg border">
      <figcaption className="flex items-center justify-between gap-2 border-b bg-muted/50 px-3 py-1.5">
        <span className="font-mono text-xs">{name}</span>
        <span className="flex gap-1">
          <Button type="button" variant="ghost" size="sm" onClick={() => void copy()}>
            {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
            {copied ? 'Copied' : 'Copy'}
          </Button>
          <Button asChild variant="ghost" size="sm">
            <a download={name} href={`data:text/plain;charset=utf-8,${encodeURIComponent(content)}`}>
              <Download aria-hidden /> Download
            </a>
          </Button>
        </span>
      </figcaption>
      <pre tabIndex={0} aria-label={name} className="max-h-96 overflow-auto p-3 font-mono text-xs leading-relaxed">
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
              <span className="font-mono text-xs break-all">{fact.value}</span>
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
    <ul className="space-y-3">
      {items.map((item) => (
        <li key={item.service} className="rounded-xl border p-4">
          <details open={items.length === 1}>
            <summary className="cursor-pointer font-medium">
              {item.service} <span className="font-mono text-xs font-normal text-muted-foreground">{item.path}</span>
            </summary>
            <div className="mt-4 space-y-4">
              <Decisions item={item} />
              {item.assumptions.length ? (
                <div className="text-sm">
                  <p className="font-medium">Assumptions to check</p>
                  <ul className="mt-1 list-disc space-y-1 pl-5 text-muted-foreground">
                    {item.assumptions.map((text) => (
                      <li key={text}>{text}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {item.release_command ? (
                <p className="text-sm">
                  Before each release: <code className="font-mono text-xs">{item.release_command}</code>
                </p>
              ) : null}
              <FileBlock name="Dockerfile" content={item.dockerfile} />
              <FileBlock name=".dockerignore" content={item.dockerignore} />
            </div>
          </details>
        </li>
      ))}
    </ul>
  )
}
