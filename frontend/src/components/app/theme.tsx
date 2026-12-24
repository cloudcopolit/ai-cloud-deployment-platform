'use client'

import { Monitor, Moon, Sun } from 'lucide-react'
import { ThemeProvider as NextThemes, useTheme } from 'next-themes'
import { usePathname } from 'next/navigation'
import { useSyncExternalStore } from 'react'

import type { Plain } from '@/lib/text/say'
import { useText } from '#text'

/** The landing page is black for everybody: it is one picture, and nobody works on it. */
const ALWAYS_DARK = ['/', '/ar']

/**
 * The product follows the device until somebody chooses; the choice stays in the browser.
 * `nonce` is for pages whose policy allows no other inline script.
 */
export function ThemeProvider({ children, nonce }: { children: React.ReactNode; nonce?: string }) {
  const landing = ALWAYS_DARK.includes(usePathname() ?? '')
  return (
    <NextThemes
      attribute="class"
      defaultTheme="system"
      enableSystem
      forcedTheme={landing ? 'dark' : undefined}
      disableTransitionOnChange
      nonce={nonce}
    >
      {children}
    </NextThemes>
  )
}

const OPTIONS: { value: string; label: Plain; Icon: typeof Sun }[] = [
  { value: 'light', label: 'Light theme', Icon: Sun },
  { value: 'dark', label: 'Black theme', Icon: Moon },
  { value: 'system', label: 'System theme', Icon: Monitor }
]

const subscribe = () => () => {}

/** Three-way theme switch; rendered as a radio group so screen readers announce the choice. */
export function ThemeToggle() {
  const t = useText()
  const { theme, setTheme } = useTheme()
  // next-themes only knows the theme after hydration
  const mounted = useSyncExternalStore(
    subscribe,
    () => true,
    () => false
  )
  return (
    <div role="radiogroup" aria-label={t('Color theme')} className="flex rounded-lg border p-0.5">
      {OPTIONS.map(({ value, label, Icon }) => {
        const active = mounted && theme === value
        return (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={active}
            aria-label={t(label)}
            title={t(label)}
            onClick={() => setTheme(value)}
            className={`rounded-md p-1.5 ${active ? 'bg-muted text-foreground' : 'text-muted-foreground hover:text-foreground'}`}
          >
            <Icon className="size-4" aria-hidden />
          </button>
        )
      })}
    </div>
  )
}
