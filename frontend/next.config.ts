import type { NextConfig } from 'next'

// A page that approves changes to a customer's AWS account must never be framed by another site.
// The policy for scripts has a nonce for each answer, so it is in src/proxy.ts. That is also why no
// part of a page is prepared in advance (cacheComponents): prepared scripts cannot carry a nonce.
// Browsers ignore Strict-Transport-Security over plain HTTP, so local development is unaffected.
const SECURITY_HEADERS = [
  { key: 'X-Frame-Options', value: 'DENY' },
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  { key: 'Permissions-Policy', value: 'camera=(), geolocation=(), microphone=()' },
  { key: 'Strict-Transport-Security', value: 'max-age=31536000' }
]

const nextConfig: NextConfig = {
  // "standalone" while an image is built: only the files that the server really reads
  output: process.env.NEXT_OUTPUT as NextConfig['output'],
  poweredByHeader: false,
  headers: async () => [{ source: '/:path*', headers: SECURITY_HEADERS }],
  turbopack: {
    rules: {
      '*.css': {
        loaders: ['@tailwindcss/turbopack'],
        as: '*.css'
      }
    }
  }
}

export default nextConfig
