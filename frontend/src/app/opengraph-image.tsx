import { ImageResponse } from 'next/og'

import { SITE } from '@/lib/site'

export const alt = SITE.title
export const size = { width: 1200, height: 630 }
export const contentType = 'image/png'

const CELLS = [
  { sign: '−', word: 'Removed', count: '1', color: '#ff8a80' },
  { sign: '±', word: 'Replaced', count: '1', color: '#f2b84b' },
  { sign: '~', word: 'Changed', count: '1', color: '#e8ebf0' },
  { sign: '+', word: 'New', count: '2', color: '#a8b0bd' }
]

/** The preview of a shared link: the promise, and the first line of a plan. */
export default function OpenGraphImage() {
  return new ImageResponse(
    <div
      style={{
        width: '100%',
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        padding: 72,
        color: '#e8ebf0',
        background: '#0b0e13'
      }}
    >
      <div style={{ display: 'flex', fontSize: 36, fontWeight: 600 }}>{SITE.name}</div>
      <div style={{ display: 'flex', fontSize: 78, fontWeight: 700, lineHeight: 1.08, maxWidth: 940 }}>
        Know what changes in your cloud before it changes
      </div>
      <div style={{ display: 'flex', border: '2px solid #3a4250', borderRadius: 12 }}>
        {CELLS.map(({ sign, word, count, color }, i) => (
          <div
            key={word}
            style={{
              display: 'flex',
              flex: 1,
              alignItems: 'baseline',
              gap: 14,
              padding: '18px 26px',
              borderLeft: i ? '2px solid #3a4250' : 'none',
              fontSize: 30,
              color
            }}
          >
            <span style={{ fontWeight: 700 }}>
              {sign}
              {count}
            </span>
            <span>{word}</span>
          </div>
        ))}
      </div>
    </div>,
    size
  )
}
