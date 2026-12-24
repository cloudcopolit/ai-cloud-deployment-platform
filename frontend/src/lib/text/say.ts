import { cloneElement, createElement, Fragment, isValidElement, type ReactNode } from 'react'

import type { ARABIC } from './arabic'
import { inLanguage, type Language } from './language'

/* The English sentence is its own name: the pages stay readable, English needs no dictionary, and a
   sentence without Arabic does not compile (ADR-086). */

/** Arabic has six forms for a number; `other` is used where one is missing. */
export type Forms = { other: string } & Partial<Record<Exclude<Intl.LDMLPluralRule, 'other'>, string>>
export type Dictionary = Record<string, string | Forms>

export type Text = keyof typeof ARABIC
type Names<S extends string> = S extends `${string}{${infer Name}}${infer Rest}` ? Name | Names<Rest> : never
/** A sentence without places to fill in: what a table of labels may hold. */
export type Plain = { [K in Text]: [Names<K>] extends [never] ? K : never }[Text]

export type Say = {
  language: Language;
  (text: Plain): string
  /** `{count}` chooses the form, too */
  <K extends Exclude<Text, Plain>>(text: K, values: Record<Names<K>, string | number>): string
  /** the same with links and other elements in the places */
  rich: <K extends Exclude<Text, Plain>>(text: K, values: Record<Names<K>, ReactNode>) => ReactNode
  /** a text from the API: translated when it is known, and as it came when it is not */
  known: (text: string) => string
  /** "a and b" */
  and: (parts: string[]) => string
  /** "a, b" */
  list: (parts: string[]) => string
  /** where a link leads in this language */
  to: (href: string) => string
}

const PLACE = /\{(\w+)\}/
const ARABIC_LETTER = /\p{Script=Arabic}/u

/** Between Arabic words "$200" and "10%" would turn around: a number behind an Arabic letter takes
 *  its direction. These two marks, which nobody sees, keep such a value as it is written. */
const asWritten = (value: string) => (ARABIC_LETTER.test(value) ? value : `\u2066${value}\u2069`)

export function makeSay(language: Language, dictionary?: Dictionary): Say {
  const both = new Intl.ListFormat(language)
  const rules = dictionary ? new Intl.PluralRules(language) : null

  function find(text: string, count?: unknown): string {
    const found = dictionary && Object.hasOwn(dictionary, text) ? dictionary[text] : text
    if (typeof found === 'string') return found
    return found[typeof count === 'number' && rules ? rules.select(count) : 'other'] ?? found.other
  }

  const say = (text: string, values: Record<string, string | number> = {}) =>
    find(text, values.count).replace(new RegExp(PLACE, 'g'), (whole, name: string) => {
      const value = values[name] ?? whole
      return language === 'ar' && typeof value === 'string' ? asWritten(value) : String(value)
    })

  const rich = (text: string, values: Record<string, ReactNode>) =>
    find(text, values.count)
      .split(PLACE)
      .map((part, i) => {
        if (i % 2 === 0) return part
        const value = values[part]
        return isValidElement(value) ? cloneElement(value, { key: i }) : createElement(Fragment, { key: i }, value)
      })

  return Object.assign(say, {
    language,
    rich,
    known: find,
    and: (parts: string[]) => both.format(parts),
    list: (parts: string[]) => (language === 'ar' ? parts.map(asWritten).join('، ') : parts.join(', ')),
    to: (href: string) => inLanguage(language, href)
  }) as unknown as Say
}

export const ENGLISH = makeSay('en')
