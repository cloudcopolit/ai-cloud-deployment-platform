import type { Metadata } from 'next'
import { headers } from 'next/headers'

import { ThemeProvider } from '@/components/app/theme'
import { Toaster } from '@/components/ui/sonner'
import { FONTS } from '@/lib/fonts'
import './globals.css'

export const metadata: Metadata = {
  title: { default: 'CloudPilot operations', template: '%s · CloudPilot operations' },
  robots: { index: false, follow: false }
}

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const nonce = (await headers()).get('x-nonce') ?? undefined
  return (
    <html lang="en" suppressHydrationWarning className={FONTS}>
      <body className="min-h-screen bg-background text-foreground antialiased">
        <ThemeProvider nonce={nonce}>
          {children}
          <Toaster />
        </ThemeProvider>
      </body>
    </html>
  )
}
