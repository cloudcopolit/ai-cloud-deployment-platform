// WCAG 2.2 contrast of the design tokens (node scripts/contrast.mjs), read from globals.css.
// 4.5 for text, 3.0 for the edges of controls and focus (WCAG 1.4.3, 1.4.11).
import { readFileSync } from 'node:fs'

const css = readFileSync(new URL('../src/app/globals.css', import.meta.url), 'utf8')

const block = (start) => {
  const from = css.indexOf(`\n${start} {`)
  return Object.fromEntries(
    [...css.slice(from, css.indexOf('\n}', from)).matchAll(/--([\w-]+): (#[0-9a-f]{6});/g)].map((m) => [m[1], m[2]])
  )
}
const light = block(':root')
const THEMES = { light, dark: { ...light, ...block('.dark') } }

const luminance = (hex) => {
  const [r, g, b] = [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const contrast = (a, b) => {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (high + 0.05) / (low + 0.05)
}

const SURFACES = ['background', 'card', 'popover', 'muted', 'secondary', 'sidebar']
const TEXT = ['foreground', 'muted-foreground']
const COLORED = ['primary', 'destructive', 'warning', 'success', 'info', 'accent-strong']
// [text or line, surface, required]
const PAIRS = [
  ...SURFACES.flatMap((surface) => TEXT.map((text) => [text, surface, 4.5])),
  ...['background', 'card', 'popover', 'muted'].flatMap((surface) => COLORED.map((color) => [color, surface, 4.5])),
  ['primary-foreground', 'primary', 4.5],
  ['background', 'foreground', 4.5], // production, tooltips
  ...['input', 'border-strong', 'ring'].flatMap((line) => ['background', 'card', 'popover'].map((surface) => [line, surface, 3]))
]

let failed = 0
for (const [theme, tokens] of Object.entries(THEMES))
  for (const [front, back, need] of PAIRS) {
    if (!tokens[front] || !tokens[back]) throw new Error(`${theme}: no value for ${front} or ${back}`)
    const ratio = contrast(tokens[front], tokens[back])
    if (ratio >= need) continue
    failed++
    console.error(`${theme}: ${front} on ${back} is ${(Math.floor(ratio * 100) / 100).toFixed(2)}, needs ${need}`)
  }
console.log(`${Object.keys(THEMES).length * PAIRS.length} pairs, ${failed} below WCAG 2.2 AA`)
if (failed) process.exit(1)
