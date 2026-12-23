import Link from 'next/link'

import { ThemeToggle } from '@/components/app/theme'
import { Logo } from '@/components/brand/logo'

const LINKS = [
  { href: '/guide', label: 'Guide' },
  { href: '/guide/start', label: 'First steps' },
  { href: '/guide/servers', label: 'Your own server' },
  { href: '/prices', label: 'Prices' },
  { href: '/status', label: 'Status' },
  { href: '/privacy', label: 'Privacy policy' },
  { href: '/terms', label: 'Terms of service' }
]

export function Footer() {
  return (
    <footer className="border-t">
      <div className="mx-auto grid max-w-6xl grid-cols-[1fr_auto] items-center gap-x-8 gap-y-5 px-4 py-8 text-sm sm:flex sm:px-6">
        <Logo className="h-5" />
        <ul className="col-span-2 grid grid-cols-2 gap-x-6 max-sm:order-last sm:flex sm:flex-1 sm:flex-wrap">
          {LINKS.map(({ href, label }) => (
            <li key={href}>
              <Link href={href} className="inline-flex min-h-8 items-center text-muted-foreground hover:text-foreground">
                {label}
              </Link>
            </li>
          ))}
        </ul>
        <span className="justify-self-end sm:hidden">
          <ThemeToggle />
        </span>
        <p className="col-span-2 text-muted-foreground max-sm:order-last">© 2026 CloudPilot</p>
      </div>
    </footer>
  )
}
