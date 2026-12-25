import { expect, test } from 'vitest'

import { mirrored, pathBetween, type Shape } from './shape'

const at = (x: number, y: number) => ({ x, y, width: 100, height: 40 })

test('a link leaves and enters on the sides that face each other', () => {
  expect(pathBetween(at(0, 0), at(200, 0), 'step')).toBe('M 100 20 L 200 20')
  expect(pathBetween(at(200, 0), at(0, 0), 'step')).toBe('M 200 20 L 100 20')
  expect(pathBetween(at(0, 0), at(0, 60), 'step')).toBe('M 50 40 L 50 60')
  expect(pathBetween(at(0, 60), at(0, 0), 'curve')).toBe('M 50 60 C 50 50 50 50 50 40')
})

test('corners are round, and never larger than the way to go', () => {
  expect(pathBetween(at(0, 0), at(200, 100), 'step')).toBe(
    'M 100 20 L 138 20 Q 150 20 150 32 L 150 108 Q 150 120 162 120 L 200 120'
  )
  expect(pathBetween(at(0, 0), at(200, 10), 'step')).toContain('Q 150 20 150 25')
})

test('parts of one column with others between them are joined around the outside', () => {
  expect(pathBetween(at(0, 0), at(0, 200), 'curve')).toBe('M 100 20 C 136 20 136 220 100 220')
})

test('from right to left the drawing is mirrored', () => {
  const shape: Shape<null> = {
    width: 300,
    height: 100,
    parts: [{ id: 'a', label: 'A', data: null, ...at(0, 0) }],
    frames: [{ id: 'f', title: 'F', x: 150, y: 0, width: 150, height: 100 }],
    links: [],
    lines: 'step'
  }
  expect(mirrored(shape).parts[0].x).toBe(200)
  expect(mirrored(shape).frames[0].x).toBe(0)
  expect(mirrored(mirrored(shape))).toEqual(shape)
})
