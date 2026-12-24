export type Language = 'en' | 'ar'

export const LANGUAGES: Record<Language, { name: string; direction: 'ltr' | 'rtl' }> = {
  en: { name: 'English', direction: 'ltr' },
  ar: { name: 'العربية', direction: 'rtl' }
}

/** Remembers the language somebody read last, for the pages they reach without choosing (sign-in). */
export const LANGUAGE_COOKIE = 'language'

/** Pages that exist in both languages, each at an address of its own: /prices and /ar/prices. A page
 *  is here only when all of it speaks Arabic; half of one would be worse than none. */
const IN_ARABIC =
  /^\/(?:prices|status|login|invite|guide(?:\/[\w-]+)?|dashboard|projects\/[\da-f-]{36}\/deployments\/[\da-f-]{36})?$/

export const hasArabic = (path: string): boolean => IN_ARABIC.test(path)

/** Pages people are sent to without choosing a language: by a sign-in, an e-mail or an invitation.
 *  They open in the one that was read last; the public pages open in that of their address. */
export const opensAsLastRead = (path: string): boolean =>
  /^\/(?:login|invite|dashboard|projects\/.+)$/.test(path) && hasArabic(path)

export const asLanguage = (value: string | null | undefined): Language => (value === 'ar' ? 'ar' : 'en')

/** The language an address asks for, and the page it means. */
export function readAddress(pathname: string): { language: Language; path: string } {
  if (pathname !== '/ar' && !pathname.startsWith('/ar/')) return { language: 'en', path: pathname }
  return { language: 'ar', path: pathname.slice(3) || '/' }
}

/** Where a link leads for somebody who reads this language. A page without Arabic stays as it is. */
export function inLanguage(language: Language, href: string): string {
  const [, path, rest] = /^([^?#]*)(.*)$/.exec(href) ?? ['', href, '']
  if (language === 'en' || !hasArabic(path)) return href
  return `/ar${path === '/' ? '' : path}${rest}`
}
