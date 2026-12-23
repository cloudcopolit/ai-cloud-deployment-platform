import localFont from 'next/font/local'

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

/** Class names for <html>; the stylesheet uses the variables they define. */
export const FONTS = `${rajdhani.variable} ${rajdhaniExt.variable}`
