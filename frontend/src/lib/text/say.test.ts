import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { renderToStaticMarkup } from 'react-dom/server'
import { createElement } from 'react'
import { describe, expect, it } from 'vitest'

import { ARABIC } from './arabic'
import { hasArabic, inLanguage, readAddress } from './language'
import { ENGLISH, makeSay, type Dictionary } from './say'

const arabic = makeSay('ar', ARABIC)
const places = (text: string) => [...new Set(text.match(/\{\w+\}/g))].sort()

describe('a text in two languages', () => {
  it('is itself in English, and translated in Arabic', () => {
    expect(ENGLISH('Prices')).toBe('Prices')
    expect(arabic('Prices')).toBe('الأسعار')
  })

  it('takes the form that Arabic has for a number', () => {
    const projects = (count: number) => arabic('{count} projects', { count })
    expect([2, 3, 10, 11, 100].map(projects)).toEqual(['مشروعان', '3 مشاريع', '10 مشاريع', '11 مشروعًا', '100 مشروعًا'])
    expect(ENGLISH('{count} projects', { count: 3 })).toBe('3 projects')
  })

  it('keeps an amount as it is written between Arabic words', () => {
    expect(arabic('budget {amount}', { amount: '$200.00' })).toBe('الميزانية \u2066$200.00\u2069')
    expect(arabic('{environments}, no production', { environments: arabic('1 environment') })).toBe('بيئة واحدة، بدون بيئة إنتاج')
  })

  it('takes links into a sentence', () => {
    const joined = arabic.rich('Join {team}', { team: createElement('bdi', null, 'Acme') })
    expect(renderToStaticMarkup(createElement('p', null, joined))).toBe('<p>انضم إلى <bdi>Acme</bdi></p>')
  })

  it('leaves a text of the API as it came when nobody translated it', () => {
    expect(arabic.known('Website and API')).toBe('الموقع وواجهة API')
    expect(arabic.known('Something new')).toBe('Something new')
    expect(arabic.known('constructor')).toBe('constructor')
  })

  it('has the same places in both languages, except a number that the word itself says', () => {
    for (const [english, said] of Object.entries(ARABIC as Dictionary)) {
      const forms = typeof said === 'string' ? { other: said } : said
      for (const [form, text] of Object.entries(forms)) {
        const wanted = places(english).filter((name) => !(name === '{count}' && ['one', 'two'].includes(form)))
        expect(places(text), english).toEqual(wanted)
      }
    }
  })

  it('holds no sentence that no page says any more', () => {
    const files = readdirSync('src', { recursive: true, encoding: 'utf8' })
      .filter((name) => /\.tsx?$/.test(name) && !name.includes('text/arabic') && !name.includes('openapi'))
      .map((name) => readFileSync(join('src', name), 'utf8'))
      .join('\n')
      .replaceAll("\\'", "'")
    const fromApi = readFileSync('src/lib/text/arabic/from-the-api.ts', 'utf8')
    const unused = Object.keys(ARABIC).filter((text) => !fromApi.includes(text) && !files.includes(text))
    expect(unused).toEqual([])
  })
})

describe('an address in two languages', () => {
  it('names the language first', () => {
    expect(readAddress('/ar/guide/start')).toEqual({ language: 'ar', path: '/guide/start' })
    expect(readAddress('/ar')).toEqual({ language: 'ar', path: '/' })
    expect(readAddress('/architecture')).toEqual({ language: 'en', path: '/architecture' })
  })

  it('leads to the Arabic page only where there is one', () => {
    expect(inLanguage('ar', '/')).toBe('/ar')
    expect(inLanguage('ar', '/#places')).toBe('/ar#places')
    expect(inLanguage('ar', '/login?next=/invite')).toBe('/ar/login?next=/invite')
    expect(inLanguage('ar', '/terms')).toBe('/terms')
    expect(inLanguage('en', '/prices')).toBe('/prices')
    expect(hasArabic('/projects')).toBe(false)
  })
})
