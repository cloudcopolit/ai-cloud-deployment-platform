import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

import { GUIDE_IN_ARABIC, GUIDE_PAGES } from '@/lib/guide'
import { parseInline, parseMarkdown } from './markdown'

const FOLDER = join(__dirname, '../../../../backend/app/knowledge/guide')

describe('the Markdown of the guide', () => {
  it('reads bold words, code and links, and leaves the rest as text', () => {
    expect(parseInline('Open **Servers**, run `status` and [read](aws.md#disconnect) <b>on</b>.')).toEqual([
      { kind: 'text', text: 'Open ' },
      { kind: 'strong', text: 'Servers' },
      { kind: 'text', text: ', run ' },
      { kind: 'code', text: 'status' },
      { kind: 'text', text: ' and ' },
      { kind: 'link', text: 'read', href: '/guide/aws#disconnect' },
      { kind: 'text', text: ' <b>on</b>.' }
    ])
  })

  it('makes no link to another site', () => {
    expect(parseInline('[x](https://example.com) [y](javascript:alert)')).toEqual([
      { kind: 'text', text: '[x](https://example.com) [y](javascript:alert)' }
    ])
  })

  it('links to other pages of CloudPilot', () => {
    expect(parseInline('[policy](/privacy)')).toEqual([{ kind: 'link', text: 'policy', href: '/privacy' }])
    expect(parseInline('[x](//evil/x)')).toMatchObject([{ kind: 'text' }])
  })

  it('reads paragraphs, both kinds of lists, and code with empty lines', () => {
    const blocks = parseMarkdown('One\ntwo.\n\n- a\n- b\n\n1. first\n2. second\n\n```\nx\n\ny\n```\n\nEnd.')
    expect(blocks.map((block) => block.kind)).toEqual(['paragraph', 'list', 'list', 'code', 'paragraph'])
    expect(blocks[0]).toEqual({ kind: 'paragraph', inlines: [{ kind: 'text', text: 'One two.' }] })
    expect(blocks[2]).toMatchObject({ ordered: true, items: [[{ text: 'first' }], [{ text: 'second' }]] })
    expect(blocks[3]).toEqual({ kind: 'code', text: 'x\n\ny' })
  })

  it('understands everything the guide uses', () => {
    const files = readdirSync(FOLDER)
      .filter((name) => name.endsWith('.md'))
      .map((name) => name.replace('.md', ''))
    expect([...GUIDE_PAGES].sort()).toEqual(files.sort())
    for (const slug of [...GUIDE_PAGES, ...[...GUIDE_IN_ARABIC].map((page) => `ar/${page}`)]) {
      const [, , body] = readFileSync(join(FOLDER, `${slug}.md`), 'utf8').split('---\n')
      for (const section of body.split('\n## ').slice(1)) {
        const text = JSON.stringify(parseMarkdown(section.slice(section.indexOf('\n'))).filter((b) => b.kind !== 'code'))
        // nothing of the notation is left over
        expect(text, `${slug}: ${section.slice(0, 40)}`).not.toMatch(/\*\*|`|\]\(|\\n|"text":"[-#] /)
      }
    }
  })
})
