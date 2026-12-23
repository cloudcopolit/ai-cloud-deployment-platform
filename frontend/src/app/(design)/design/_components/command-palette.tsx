'use client'

import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import { Search } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '@/components/ui/dialog'

const PLACES = [
  { group: 'Waits for your decision', items: [{ label: 'Bookshop, production: release 8c21f4e', href: '/design/plan' }] },
  {
    group: 'Environments',
    items: [
      { label: 'Bookshop, production', href: '/design/environment' },
      { label: 'Invoices, live', href: '/design/environment/failing' }
    ]
  },
  { group: 'Pages', items: [{ label: 'Overview', href: '/design/overview' }, { label: 'Components', href: '/design/components' }] }
]

/** Goes places. It never changes anything: an action belongs on a page that shows what it does. */
export function CommandPalette() {
  const router = useRouter()
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== 'k' || !(event.metaKey || event.ctrlKey)) return
      event.preventDefault()
      setOpen((before) => !before)
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [])

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" className="text-muted-foreground">
          <Search aria-hidden />
          <span className="max-sm:sr-only">Go to</span>
          <kbd aria-hidden className="rounded-sm border px-1 font-mono text-xs max-sm:hidden">Ctrl K</kbd>
        </Button>
      </DialogTrigger>
      <DialogContent aria-describedby={undefined} showCloseButton={false} className="top-24 translate-y-0 gap-0 overflow-hidden p-0 sm:max-w-lg">
        <DialogTitle className="sr-only">Go to a page or an environment</DialogTitle>
        <Command label="Go to">
          <CommandInput placeholder="Go to a page, a project or an environment" />
          <CommandList>
            <CommandEmpty>Nothing here has this name.</CommandEmpty>
            {PLACES.map(({ group, items }) => (
              <CommandGroup key={group} heading={group}>
                {items.map((item) => (
                  <CommandItem
                    key={item.label}
                    value={`${group} ${item.label}`}
                    onSelect={() => {
                      setOpen(false)
                      router.push(item.href)
                    }}
                  >
                    {item.label}
                  </CommandItem>
                ))}
              </CommandGroup>
            ))}
          </CommandList>
        </Command>
      </DialogContent>
    </Dialog>
  )
}
