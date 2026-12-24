'use client'

import NextLink from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { createContext, useCallback, useContext } from 'react'

import { loadPage } from '@/lib/load-page'
import { inLanguage, readAddress, type Language } from '@/lib/text/language'
import { useText } from '#text'

/** The language somebody reads, also on a page that exists in English only. */
const Reads = createContext<Language | null>(null)

export function Reader({ language, children }: { language: Language; children: React.ReactNode }) {
  return <Reads value={language}>{children}</Reads>
}

/** The page somebody is on, whatever its language. */
export const usePage = () => readAddress(usePathname()).path

/** Where a link of the product leads. `turns`: to a page in the other language, whose frame (language,
 *  direction) has to be made anew, so it is loaded and not changed in place. */
function useWay() {
  const { language } = useText()
  const reads = useContext(Reads) ?? language
  return useCallback(
    (href: string) => {
      const to = inLanguage(reads, href)
      return { to, turns: to.startsWith('/') && readAddress(to.split(/[?#]/)[0]).language !== language }
    },
    [language, reads]
  )
}

/** The link of the signed-in pages. */
export default function Link({
  href,
  prefetch,
  ...rest
}: Omit<React.ComponentProps<typeof NextLink>, 'href'> & { href: string }) {
  const { to, turns } = useWay()(href)
  return turns ? <a href={to} {...rest} /> : <NextLink href={to} prefetch={prefetch} {...rest} />
}

/** The same for a page somebody is taken to after they did something. */
export function useGo() {
  const way = useWay()
  const router = useRouter()
  return useCallback(
    (href: string) => {
      const { to, turns } = way(href)
      if (turns) loadPage(to)
      else router.push(to)
    },
    [router, way]
  )
}
