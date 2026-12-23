import { headers } from 'next/headers'
import { use } from 'react'

import { hasArabic, inLanguage, LANGUAGES } from '@/lib/text/language'
import { useText } from '#text'

/** The same page in the other language, where there is one; else its start page. A plain link: the
 *  frame of the document changes with the language, so the page is loaded anew. */
export function OtherLanguage({ className }: { className?: string }) {
  const t = useText()
  const here = use(headers()).get('x-page') ?? '/'
  const path = here.split('?')[0]
  const other = t.language === 'ar' ? 'en' : 'ar'
  // the choice of English has to be said where nobody chose a page (src/proxy.ts)
  const href =
    other === 'en'
      ? `${path}${path === '/login' || path === '/invite' ? '?language=en' : ''}`
      : inLanguage('ar', hasArabic(path) ? path : '/')
  return (
    <a
      href={href}
      hrefLang={other}
      lang={other}
      className={`inline-flex min-h-9 items-center text-sm text-muted-foreground hover:text-foreground ${className ?? ''}`}
    >
      {LANGUAGES[other].name}
    </a>
  )
}
