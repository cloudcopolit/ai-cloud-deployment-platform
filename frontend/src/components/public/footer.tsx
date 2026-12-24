import Link from 'next/link'

import { ThemeToggle } from '@/components/app/theme'
import { Logo } from '@/components/brand/logo'
import { hasArabic } from '@/lib/text/language'
import type { Plain } from '@/lib/text/say'
import { useText } from '#text'
import { OtherLanguage } from './other-language'

const LINKS: { href: string; label: Plain }[] = [
  { href: '/guide', label: 'Guide' },
  { href: '/guide/start', label: 'First steps' },
  { href: '/guide/servers', label: 'Your own server' },
  { href: '/prices', label: 'Prices' },
  { href: '/status', label: 'Status' },
  { href: '/privacy', label: 'Privacy policy' },
  { href: '/terms', label: 'Terms of service' }
]

/** `theme` is off where the page has one look for everybody. */
export function Footer({ note, theme = true }: { note?: string; theme?: boolean }) {
  const t = useText()
  return (
    <footer className="border-t">
      <div className="mx-auto grid max-w-6xl grid-cols-[1fr_auto] items-center gap-x-8 gap-y-5 px-4 py-8 text-sm sm:flex sm:px-6">
        <Logo surface={theme ? 'theme' : 'dark'} className="h-5" />
        <ul className="col-span-2 grid grid-cols-2 gap-x-6 max-sm:order-last sm:flex sm:flex-1 sm:flex-wrap">
          {LINKS.map(({ href, label }) => (
            <li key={href}>
              <Link
                href={t.to(href)}
                hrefLang={hasArabic(href) ? undefined : 'en'}
                className="inline-flex min-h-8 items-center text-muted-foreground hover:text-foreground"
              >
                {t(label)}
              </Link>
            </li>
          ))}
        </ul>
        <span className="flex items-center gap-4 justify-self-end sm:hidden">
          <OtherLanguage />
          {theme ? <ThemeToggle /> : null}
        </span>
        <p className="col-span-2 text-muted-foreground max-sm:order-last">© 2026 CloudPilot</p>
      </div>
      {note ? <p className="mx-auto max-w-6xl px-4 pb-8 text-sm text-muted-foreground sm:px-6">{note}</p> : null}
    </footer>
  )
}
