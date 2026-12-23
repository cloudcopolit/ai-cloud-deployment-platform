import Link from 'next/link'

import { Prose } from './prose'

export type ArticleSection = { anchor: string; heading: string; text: string; codes?: string[] }

/** A long text with a list of its parts next to it. */
export function Article({
  title,
  summary,
  sections,
  back,
  children
}: {
  title: string
  summary: string
  sections: ArticleSection[]
  back?: { href: string; label: string }
  children?: React.ReactNode
}) {
  return (
    <div className="grid gap-10 lg:grid-cols-[14rem_minmax(0,1fr)]">
      <nav aria-label="On this page" className="h-fit text-sm lg:sticky lg:top-20">
        {back ? (
          <Link href={back.href} className="text-muted-foreground hover:text-foreground">
            {back.label}
          </Link>
        ) : null}
        <ul className="mt-3 max-h-[70vh] space-y-1.5 overflow-y-auto border-l pl-3">
          {sections.map((section) => (
            <li key={section.anchor}>
              <a href={`#${section.anchor}`} className="text-muted-foreground hover:text-foreground">
                {section.heading}
              </a>
            </li>
          ))}
        </ul>
      </nav>
      <article className="max-w-3xl space-y-10">
        <header className="space-y-2 border-b pb-6">
          <h1 className="font-display text-3xl font-semibold sm:text-4xl">{title}</h1>
          <p className="text-lg text-muted-foreground">{summary}</p>
        </header>
        {children}
        {sections.map((section) => (
          <section key={section.anchor} id={section.anchor} className="scroll-mt-20 space-y-3">
            {/* an error message links to its code */}
            {section.codes?.map((code) => (
              <span key={code} id={code} className="block scroll-mt-20" />
            ))}
            <h2 className="font-display text-xl font-semibold">{section.heading}</h2>
            {section.codes?.length ? (
              <p className="font-mono text-xs text-muted-foreground">{section.codes.join(' · ')}</p>
            ) : null}
            <Prose text={section.text} />
          </section>
        ))}
      </article>
    </div>
  )
}
