import { LANGUAGES } from '@/lib/text/language'

/** Words that somebody wrote, or that the API says in English, inside a page of either language:
 *  drawn and read aloud in the language they are in. */
export function Written({ as: Tag = 'span', text, className }: { as?: 'span' | 'p' | 'h3'; text: string; className?: string }) {
  const language = /\p{Script=Arabic}/u.test(text) ? 'ar' : 'en'
  return (
    <Tag lang={language} dir={LANGUAGES[language].direction} className={className}>
      {text}
    </Tag>
  )
}
