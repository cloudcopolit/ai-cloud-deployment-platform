import Link from 'next/link'

import { Disclosure } from '@/components/app/disclosure'
import { useText } from '#text'
import { Prose } from './prose'

export type ArticleSection = { anchor: string; heading: string; text: string; codes?: string[] }

function Parts({ sections, className }: { sections: ArticleSection[]; className: string }) {
  return (
    <ul className={className}>
      {sections.map((section) => (
        <li key={section.anchor}>
          <a href={`#${section.anchor}`} className="inline-flex min-h-6 items-center text-muted-foreground hover:text-foreground">
            {section.heading}
          </a>
        </li>
      ))}
    </ul>
  )
}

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
  const t = useText()
  return (
    <div className="grid gap-6 lg:gap-10 lg:grid-cols-[14rem_minmax(0,1fr)]">
      <nav aria-label={t('On this page')} className="h-fit text-sm lg:sticky lg:top-24">
        {back ? (
          <Link href={back.href} className="inline-flex min-h-6 items-center text-muted-foreground hover:text-foreground">
            {back.label}
          </Link>
        ) : null}
        <Disclosure title={t('On this page')} className="mt-1 lg:hidden">
          <Parts sections={sections} className="space-y-1.5 ps-6" />
        </Disclosure>
        <Parts sections={sections} className="mt-3 max-h-[70vh] space-y-1.5 overflow-y-auto border-s ps-3 max-lg:hidden" />
      </nav>
      <article className="max-w-3xl space-y-10">
        <header className="space-y-2 border-b pb-6">
          <h1 className="font-brand text-4xl font-semibold sm:text-5xl">{title}</h1>
          <p className="text-lg text-muted-foreground">{summary}</p>
        </header>
        {children}
        {sections.map((section) => (
          <section key={section.anchor} id={section.anchor} className="scroll-mt-24 space-y-3">
            {/* an error message links to its code */}
            {section.codes?.map((code) => (
              <span key={code} id={code} className="block scroll-mt-24" />
            ))}
            <h2 className="text-xl font-semibold">{section.heading}</h2>
            {section.codes?.length ? <p className="font-mono text-xs text-muted-foreground">{section.codes.join(', ')}</p> : null}
            <Prose text={section.text} />
          </section>
        ))}
      </article>
    </div>
  )
}
