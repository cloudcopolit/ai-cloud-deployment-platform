import { cache } from 'react'
import { codeToTokensBase, createCssVariablesTheme, type BundledLanguage } from 'shiki'

import { CopyButton } from '@/components/app/copy-button'

const theme = createCssVariablesTheme({ name: 'cloudpilot', variablePrefix: '--shiki-' })

/** Colored on the server: the browser gets the finished text and no highlighter. */
const colored = cache((code: string, language: BundledLanguage) => codeToTokensBase(code, { lang: language, theme }))

export async function CodeBlock({ code, language, title }: { code: string; language: BundledLanguage; title: string }) {
  const lines = await colored(code, language)
  return (
    <figure className="overflow-hidden rounded-xl border">
      <figcaption className="flex items-center justify-between border-b bg-muted ps-3.5 pe-1.5 text-xs text-muted-foreground">
        <span className="font-mono">{title}</span>
        <CopyButton text={code} what={title} />
      </figcaption>
      <pre tabIndex={0} dir="ltr" aria-label={title} className="overflow-x-auto py-2.5 font-mono text-[0.8125rem] leading-5">
        <code className="grid min-w-max">
          {lines.map((line, i) => (
            <span key={i} className="flex pe-4">
              <span aria-hidden className="w-11 shrink-0 pe-3 text-end text-muted-foreground select-none">
                {i + 1}
              </span>
              <span>
                {line.map((token, j) => (
                  <span key={j} style={{ color: token.color }}>
                    {token.content}
                  </span>
                ))}
                {'\n'}
              </span>
            </span>
          ))}
        </code>
      </pre>
    </figure>
  )
}
