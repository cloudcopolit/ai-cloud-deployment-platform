import localFont from 'next/font/local'

/* The typeface of the logo, for the headings of public pages. Imported only there, so signed-in
   pages do not load it. Files come from @fontsource/rajdhani. */
const rajdhani = localFont({
  src: [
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

/** Class name for the frame of a public page; `font-brand` uses it. */
export const BRAND_FONT = rajdhani.variable
