'use client'

import { usePage } from '@/components/app/link'
import { hasArabic, inLanguage, LANGUAGES } from '@/lib/text/language'
import { useText } from '#text'

/** This page in the other language, where there is one. */
export function OtherLanguage() {
  const { language } = useText()
  const page = usePage()
  if (!hasArabic(page)) return null
  const other = language === 'ar' ? 'en' : 'ar'
  return (
    // a plain link: the frame of the document changes with the language
    <a
      href={other === 'ar' ? inLanguage('ar', page) : `${page}?language=en`}
      hrefLang={other}
      lang={other}
      className="inline-flex min-h-9 shrink-0 items-center rounded-md px-1.5 text-sm text-muted-foreground hover:text-foreground"
    >
      {LANGUAGES[other].name}
    </a>
  )
}
