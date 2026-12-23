import { describe, expect, it } from 'vitest'

import { diffLines, hunks } from './diff'

const short = (before: string, after: string) =>
  diffLines(before, after).map((line) => ({ same: ' ', added: '+', removed: '-' })[line.kind] + line.text)

describe('differences between two files', () => {
  it('marks a changed line as removed and added, in this order', () => {
    expect(short('a\nb\nc', 'a\nB\nc')).toEqual([' a', '-b', '+B', ' c'])
  })
  it('numbers the lines of both files', () => {
    expect(diffLines('a\nb', 'b').map((line) => [line.before, line.after])).toEqual([[1, null], [2, 1]])
  })
  it('keeps equal files equal', () => {
    expect(hunks(diffLines('a\nb', 'a\nb'))).toEqual([])
  })
  it('leaves out what is far from a change, and says how much', () => {
    const before = Array.from({ length: 20 }, (_, i) => `line ${i}`)
    const after = before.with(10, 'other')
    const parts = hunks(diffLines(before.join('\n'), after.join('\n')), 2)
    expect(parts).toHaveLength(1)
    expect(parts[0]?.skipped).toBe(8)
    expect(parts[0]?.lines).toHaveLength(6)
  })
})
