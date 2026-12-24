import { describe, expect, it } from 'vitest'

import { folderOf, tokensOf } from './hcl'

describe('code of the infrastructure', () => {
  it('colors a line without losing a character of it', () => {
    for (const line of ['module "db" {', '  storage_gb = 20 # "why"', '    url = "http://${a.b}:80\\"x"', '', '}'])
      expect(
        tokensOf(line)
          .map((t) => t.text)
          .join('')
      ).toBe(line)
    expect(tokensOf('module "db" {').map((t) => t.color)).toEqual([
      'var(--shiki-token-keyword)',
      undefined,
      'var(--shiki-token-string)',
      undefined
    ])
  })

  it('puts the blocks behind the files of the application', () => {
    const files = [
      { path: 'edge.tf', shared: false },
      { path: 'modules/edge/main.tf', shared: true },
      { path: 'modules/edge/outputs.tf', shared: true }
    ]
    expect(folderOf(files)).toEqual({ own: [files[0]], blocks: [['edge', [files[1], files[2]]]] })
  })
})
