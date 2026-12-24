import type { NextConfig } from 'next'

// The content policy is in proxy.ts: it needs a value that is new for every page.
const SECURITY_HEADERS = [
  { key: 'X-Frame-Options', value: 'DENY' },
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'Referrer-Policy', value: 'no-referrer' },
  { key: 'Permissions-Policy', value: 'camera=(), geolocation=(), microphone=()' },
  { key: 'Strict-Transport-Security', value: 'max-age=31536000' },
  { key: 'X-Robots-Tag', value: 'noindex, nofollow' }
]

const nextConfig: NextConfig = {
  // "standalone" while an image is built: only the files that the server really reads
  output: process.env.NEXT_OUTPUT as NextConfig['output'],
  poweredByHeader: false,
  headers: async () => [{ source: '/:path*', headers: SECURITY_HEADERS }],
  turbopack: {
    rules: { '*.css': { loaders: ['@tailwindcss/turbopack'], as: '*.css' } }
  }
}

export default nextConfig
