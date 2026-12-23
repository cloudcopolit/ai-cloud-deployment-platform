'use client'

import { useState } from 'react'
import { Check, ChevronsUpDown } from 'lucide-react'
import { Popover } from 'radix-ui'

import { Command, CommandEmpty, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { cn } from '@/lib/utils'

export type Option = {
  value: string
  label: string
  detail?: string
  /** why it cannot be chosen; it stays in the list so that nobody looks for it */
  blocked?: string
}

/** From this many options on, a list with a search is quicker than the browser's own select. */
export const COMBOBOX_FROM = 12

/** A choice among many, with a search in what is already here. Use `Select` for short lists. */
export function Combobox({
  options,
  value,
  onChange,
  placeholder,
  noun,
  disabled,
  ...control
}: {
  options: Option[]
  value: string | null
  onChange: (value: string) => void
  placeholder: string
  /** what is searched, in the plural: "repositories" */
  noun: string
  disabled?: boolean
  id?: string
  'aria-describedby'?: string
  'aria-invalid'?: true
}) {
  const [open, setOpen] = useState(false)
  const chosen = options.find((option) => option.value === value)
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger
        type="button"
        role="combobox"
        aria-expanded={open}
        aria-haspopup="listbox"
        disabled={disabled}
        className="flex h-(--control-md,--spacing(9)) w-full items-center justify-between gap-2 rounded-lg border border-input bg-background px-2.5 text-start text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50 aria-invalid:border-destructive"
        {...control}
      >
        <span className={cn('truncate', !chosen && 'text-muted-foreground')}>{chosen?.label ?? placeholder}</span>
        <ChevronsUpDown className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          align="start"
          sideOffset={4}
          className="z-50 w-(--radix-popover-trigger-width) min-w-64 overflow-hidden rounded-xl border bg-popover shadow-lg"
        >
          {/* plain "contains": a fuzzy match would offer "warehouse" for "sho" */}
          <Command
            label={`Search ${noun}`}
            filter={(_, search, words = []) => (words.join(' ').toLowerCase().includes(search.trim().toLowerCase()) ? 1 : 0)}
          >
            <CommandInput placeholder={`Search ${options.length} ${noun}`} aria-label={`Search ${noun}`} />
            <CommandList>
              <CommandEmpty>No {noun} match.</CommandEmpty>
              {[...options.filter((option) => !option.blocked), ...options.filter((option) => option.blocked)].map((option) => (
                <CommandItem
                  key={option.value}
                  value={option.value}
                  keywords={[option.label, option.detail ?? '']}
                  disabled={Boolean(option.blocked)}
                  onSelect={() => {
                    onChange(option.value)
                    setOpen(false)
                  }}
                >
                  <Check className={cn('size-4 shrink-0', option.value !== value && 'invisible')} aria-hidden />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate">{option.label}</span>
                    {option.blocked || option.detail ? (
                      <span className="block truncate text-xs text-muted-foreground">{option.blocked ?? option.detail}</span>
                    ) : null}
                  </span>
                </CommandItem>
              ))}
            </CommandList>
          </Command>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}
