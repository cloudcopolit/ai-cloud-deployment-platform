import { ImageResponse } from 'next/og'

import { SITE } from '@/lib/site'

export const alt = SITE.title
export const size = { width: 1200, height: 630 }
export const contentType = 'image/png'

/** The preview of a shared link. */
export default function OpenGraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: '100%',
          height: '100%',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
          padding: 80,
          color: '#ffffff',
          background: 'linear-gradient(120deg, #0b1b4d 0%, #2563eb 60%, #14b8a6 100%)'
        }}
      >
        <div style={{ fontSize: 40, fontWeight: 600 }}>{SITE.name}</div>
        <div style={{ marginTop: 28, fontSize: 72, fontWeight: 700, lineHeight: 1.1 }}>
          From GitHub to your own AWS.
        </div>
        <div style={{ marginTop: 28, fontSize: 34, opacity: 0.9 }}>
          See the exact changes and the price. Approve. Deploy.
        </div>
      </div>
    ),
    size
  )
}
