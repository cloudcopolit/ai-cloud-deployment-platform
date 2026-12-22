import type { Metadata, Viewport } from 'next'
import localFont from 'next/font/local'
import { ThemeProvider } from '@/components/app/theme'
import { Toaster } from '@/components/ui/sonner'
import './globals.css'

/* Files come from @fontsource/rajdhani, so neither the build nor the browser contacts Google. */
/* Rajdhani ships 300–700; only the weights the UI uses are loaded. */
const rajdhani = localFont({
  src: [
    {
      path: '../../node_modules/@fontsource/rajdhani/files/rajdhani-latin-400-normal.woff2',
      weight: '400'
    },
    {
      path: '../../node_modules/@fontsource/rajdhani/files/rajdhani-latin-500-normal.woff2',
      weight: '500'
    },
    {
      path: '../../node_modules/@fontsource/rajdhani/files/rajdhani-latin-600-normal.woff2',
      weight: '600'
    },
    {
      path: '../../node_modules/@fontsource/rajdhani/files/rajdhani-latin-700-normal.woff2',
      weight: '700'
    }
  ],
  variable: '--font-rajdhani',
  display: 'swap'
})

/* Accented Latin letters (names, places). Not preloaded: most pages never need it. */
const rajdhaniExt = localFont({
  src: [
    {
      path: '../../node_modules/@fontsource/rajdhani/files/rajdhani-latin-ext-400-normal.woff2',
      weight: '400'
    },
    {
      path: '../../node_modules/@fontsource/rajdhani/files/rajdhani-latin-ext-500-normal.woff2',
      weight: '500'
    },
    {
      path: '../../node_modules/@fontsource/rajdhani/files/rajdhani-latin-ext-600-normal.woff2',
      weight: '600'
    },
    {
      path: '../../node_modules/@fontsource/rajdhani/files/rajdhani-latin-ext-700-normal.woff2',
      weight: '700'
    }
  ],
  variable: '--font-rajdhani-ext',
  display: 'swap',
  preload: false,
  adjustFontFallback: false
})

export const metadata: Metadata = {
  title: { default: 'CloudPilot', template: '%s · CloudPilot' },
  description:
    'CloudPilot reads your GitHub repository, explains what it found, and has AI agents propose an AWS architecture you review and approve.',
  applicationName: 'CloudPilot'
}

export const viewport: Viewport = {
  themeColor: [
    { media: '(prefers-color-scheme: light)', color: '#ffffff' },
    { media: '(prefers-color-scheme: dark)', color: '#000000' }
  ]
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning className={`${rajdhani.variable} ${rajdhaniExt.variable}`}>
      <body className="min-h-screen bg-background antialiased">
        <ThemeProvider>
          {children}
          <Toaster />
        </ThemeProvider>
      </body>
    </html>
  )
}
