'use client'

import { ArrowUpRight } from 'lucide-react'
import { useRouter } from 'next/navigation'
import { toast } from 'sonner'

import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog'
import type { Plain } from '@/lib/text/say'
import { useText } from '#text'
import { nameOf, STACK, StackLogo, WITHOUT_DOCKERFILE, type LogoName } from './logos'
import { PLACES_ON_PAGE } from './places-on-page'

const PAGES = [
  { href: '/prices', name: 'Prices' },
  { href: '/guide', name: 'Guide' },
  { href: '/status', name: 'Status' }
] as const satisfies { href: string; name: Plain }[]

/** "Go to" of the landing page: its parts, the public pages, and whether a framework works here. */
export function Finder({ onClose }: { onClose: () => void }) {
  const t = useText()
  const router = useRouter()

  function go(id: string) {
    onClose()
    // after the dialog has given the page back
    setTimeout(() => document.getElementById(id)?.scrollIntoView(), 60)
  }
  function look(name: LogoName) {
    go('stack')
    toast(nameOf(name), {
      icon: <StackLogo name={name} className="size-5" />,
      description: WITHOUT_DOCKERFILE.includes(name) ? t('Works with a Dockerfile and without one') : undefined
    })
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        aria-describedby={undefined}
        showCloseButton={false}
        className="top-24 translate-y-0 gap-0 overflow-hidden p-0 sm:max-w-lg"
      >
        <DialogTitle className="sr-only">{t('Go to a part of the page, or look for your framework')}</DialogTitle>
        <Command label={t('Go to')}>
          <CommandInput placeholder={t('Go to a part of the page, or look for your framework')} />
          <CommandList label={t('Suggestions')}>
            <CommandEmpty>{t('Nothing by that name. With a Dockerfile it still runs.')}</CommandEmpty>
            <CommandGroup heading={t('Page')}>
              {PLACES_ON_PAGE.map(({ id, name }) => (
                <CommandItem key={id} value={`${name} ${t(name)}`} onSelect={() => go(id)}>
                  <ArrowUpRight aria-hidden className="rtl:-scale-x-100" />
                  {t(name)}
                </CommandItem>
              ))}
              {PAGES.map(({ href, name }) => (
                <CommandItem
                  key={href}
                  value={`${name} ${t(name)}`}
                  onSelect={() => {
                    onClose()
                    router.push(t.to(href))
                  }}
                >
                  <ArrowUpRight aria-hidden className="rtl:-scale-x-100" />
                  {t(name)}
                </CommandItem>
              ))}
            </CommandGroup>
            <CommandGroup heading={t('Works with')}>
              {STACK.map((name) => (
                <CommandItem key={name} value={nameOf(name)} onSelect={() => look(name)}>
                  <StackLogo name={name} className="size-5" />
                  <bdi>{nameOf(name)}</bdi>
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </DialogContent>
    </Dialog>
  )
}
