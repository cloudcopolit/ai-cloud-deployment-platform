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

/* The proposed text faces (project_context/34). Not preloaded while only /design uses them. */
const plex = localFont({
  src: '../../node_modules/@fontsource-variable/ibm-plex-sans/files/ibm-plex-sans-latin-wght-normal.woff2',
  weight: '100 700',
  variable: '--font-plex',
  display: 'swap',
  preload: false
})
const plexMono = localFont({
  src: [
    { path: '../../node_modules/@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-400-normal.woff2', weight: '400' },
    { path: '../../node_modules/@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-500-normal.woff2', weight: '500' },
    { path: '../../node_modules/@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-600-normal.woff2', weight: '600' }
  ],
  variable: '--font-plex-mono',
  display: 'swap',
  preload: false,
  adjustFontFallback: false
})
/* Fetched only by pages that show Arabic letters. */
const plexArabic = localFont({
  src: [
    { path: '../../node_modules/@fontsource/ibm-plex-sans-arabic/files/ibm-plex-sans-arabic-arabic-400-normal.woff2', weight: '400' },
    { path: '../../node_modules/@fontsource/ibm-plex-sans-arabic/files/ibm-plex-sans-arabic-arabic-500-normal.woff2', weight: '500' },
    { path: '../../node_modules/@fontsource/ibm-plex-sans-arabic/files/ibm-plex-sans-arabic-arabic-600-normal.woff2', weight: '600' }
  ],
  variable: '--font-plex-arabic',
  display: 'swap',
  preload: false,
  adjustFontFallback: false,
  declarations: [{ prop: 'unicode-range', value: 'U+0600-06FF, U+0750-077F, U+0870-088E, U+0890-0891, U+0897-08E1, U+08E3-08FF, U+200C-200E, U+2010-2011, U+204F, U+2E41, U+FB50-FDFF, U+FE70-FE74, U+FE76-FEFC' }]
})

/** Class names for <html>; the stylesheet uses the variables they define. */
export const FONTS = [rajdhani, rajdhaniExt, plex, plexMono, plexArabic].map((font) => font.variable).join(' ')
