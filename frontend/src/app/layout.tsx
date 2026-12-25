import type { Metadata, Viewport } from 'next'
import { headers } from 'next/headers'

import { ThemeProvider } from '@/components/app/theme'
import { Toaster } from '@/components/ui/sonner'
import { FONTS } from '@/lib/fonts'
import { SITE, SITE_URL } from '@/lib/site'
import { ArabicTexts } from '@/lib/text/arabic-texts'
import { LANGUAGES } from '@/lib/text/language'
import { getText } from '@/lib/text/server'
import './globals.css'

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: SITE.name, template: `%s · ${SITE.name}` },
  description: SITE.description,
  applicationName: SITE.name
}

export const viewport: Viewport = {
  themeColor: [
    { media: '(prefers-color-scheme: light)', color: '#ffffff' },
    { media: '(prefers-color-scheme: dark)', color: '#000000' }
  ]
}

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const nonce = (await headers()).get('x-nonce') ?? undefined
  const t = await getText()
  const { language } = t
  return (
    <html lang={language} dir={LANGUAGES[language].direction} suppressHydrationWarning className={FONTS}>
      <body className="min-h-screen bg-background antialiased">
        <ThemeProvider nonce={nonce} alwaysDark={['/', '/ar']}>
          {language === 'ar' ? <ArabicTexts>{children}</ArabicTexts> : children}
          <Toaster containerAriaLabel={t('Notifications')} />
        </ThemeProvider>
      </body>
    </html>
  )
}
