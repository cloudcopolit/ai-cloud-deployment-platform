'use client'

import { useState } from 'react'
import { Download } from 'lucide-react'

import { CopyButton } from '@/components/app/copy-button'
import { Disclosure } from '@/components/app/disclosure'
import { ErrorState } from '@/components/app/states'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { addressOf, apiFetch } from '@/lib/api/client'
import type { ApiResult } from '@/lib/api/result'
import { InfrastructureCodeSchema, type InfrastructureCode } from '@/lib/api/schemas'
import { cn } from '@/lib/utils'
import { folderOf, tokensOf } from './hcl'
import { useText } from '#text'

type File = InfrastructureCode['files'][number]

function FileButton({ file, open, onOpen }: { file: File; open: boolean; onOpen: (path: string) => void }) {
  return (
    <li>
      <button
        type="button"
        aria-current={open ? 'true' : undefined}
        onClick={() => onOpen(file.path)}
        className={cn(
          'min-h-8 w-full truncate rounded-md px-2 text-start font-mono text-xs hover:bg-muted',
          open && 'bg-muted font-medium'
        )}
      >
        {file.path.split('/').at(-1)}
      </button>
    </li>
  )
}

function Folder({ code }: { code: InfrastructureCode }) {
  const t = useText()
  const { own, blocks } = folderOf(code.files)
  const [path, setPath] = useState(own.find((f) => f.path === 'services.tf')?.path ?? own[0]?.path ?? '')
  const file = code.files.find((f) => f.path === path)
  return (
    <div dir="ltr" className="grid overflow-hidden rounded-xl border md:grid-cols-[13rem_minmax(0,1fr)]">
      <nav aria-label={t('Files')} className="max-h-60 overflow-y-auto border-b p-2 md:max-h-[36rem] md:border-e md:border-b-0">
        <ul>
          {own.map((f) => (
            <FileButton key={f.path} file={f} open={f.path === path} onOpen={setPath} />
          ))}
        </ul>
        <p className="mt-3 mb-1 px-2 text-xs text-muted-foreground">{t('Blocks')}</p>
        {blocks.map(([name, files]) => (
          <Disclosure key={name} title={<span className="font-mono text-xs font-normal">{name}</span>}>
            <ul className="ps-4">
              {files.map((f) => (
                <FileButton key={f.path} file={f} open={f.path === path} onOpen={setPath} />
              ))}
            </ul>
          </Disclosure>
        ))}
      </nav>
      {file ? (
        <figure className="min-w-0">
          <figcaption className="flex items-center justify-between border-b bg-muted ps-3.5 pe-1.5 text-xs text-muted-foreground">
            <span className="font-mono">{file.path}</span>
            <CopyButton text={file.content} what={file.path} />
          </figcaption>
          {/* text of the API is shown as text, never as HTML */}
          <pre
            key={file.path}
            tabIndex={0}
            aria-label={file.path}
            className="max-h-[33.75rem] overflow-auto py-2.5 font-mono text-[0.8125rem] leading-5"
          >
            <code className="grid min-w-max px-3.5">
              {file.content.split('\n').map((line, i) => (
                <span key={i}>
                  {file.path.endsWith('.md')
                    ? line
                    : tokensOf(line).map((token, j) => (
                        <span key={j} style={{ color: token.color }}>
                          {token.text}
                        </span>
                      ))}
                  {'\n'}
                </span>
              ))}
            </code>
          </pre>
        </figure>
      ) : null}
    </div>
  )
}

/** The infrastructure as code: to read here, or to take along as an archive. */
export function InfrastructureCodeFolder({ path, title }: { path: string; title: string }) {
  const t = useText()
  const [asked, setAsked] = useState(false)
  const [answer, setAnswer] = useState<ApiResult<InfrastructureCode> | null>(null)

  function ask() {
    if (asked) return
    setAsked(true)
    void apiFetch(path, InfrastructureCodeSchema).then(setAnswer)
  }

  return (
    <div className="space-y-3">
      <Button asChild variant="outline" size="sm">
        <a href={addressOf(`${path}.zip`)} download>
          <Download className="size-4" aria-hidden />
          {t('Download')}
        </a>
      </Button>
      <Disclosure title={title} onOpen={ask}>
        {answer === null ? (
          <Skeleton className="h-80 w-full rounded-xl" />
        ) : answer.ok ? (
          <Folder code={answer.data} />
        ) : (
          <ErrorState failure={answer} />
        )}
      </Disclosure>
    </div>
  )
}
