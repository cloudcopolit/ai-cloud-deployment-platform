import { connection } from 'next/server'
import { Suspense } from 'react'

import { AuthHeader } from './_components/auth-header'
import { ConnectCard } from './_components/connect-card'
import { DevLogin } from './_components/dev-login'
import { EmailLogin } from './_components/email-login'

export const metadata = { title: 'Sign in', robots: { index: false } }

const ERROR_MESSAGES: Record<string, string> = {
  github_failed: 'GitHub sign-in failed. Please try again.',
  google_failed: 'Google sign-in failed. Please try again.',
  google_not_configured: 'Google sign-in is not configured yet.',
  oauth_state: 'Your sign-in attempt expired. Please try again.',
  access_denied: 'You declined the OAuth authorization.'
}

export default function ConnectGithubPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <AuthHeader />

      <main className="flex flex-1 flex-col items-center justify-center gap-6 p-4 sm:p-8">
        <Suspense fallback={null}>
          <LoginError searchParams={searchParams} />
        </Suspense>
        <ConnectCard />
        <Suspense fallback={null}>
          <DevLoginGate />
        </Suspense>
      </main>
    </div>
  )
}

async function LoginError({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams
  if (!error) return null
  return (
    <p
      role="alert"
      className="w-full max-w-204 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive"
    >
      {ERROR_MESSAGES[error] ?? 'Sign-in failed. Please try again.'}
    </p>
  )
}

/**
 * Developer and email sign-in, for local development and the end-to-end tests only. Read at
 * request time (not inlined at build), so the same image works in every environment; the backend
 * also refuses both endpoints outside development/test.
 */
async function DevLoginGate() {
  await connection()
  if (process.env.DEV_LOGIN_ENABLED !== 'true') return null
  return (
    <div className="w-full max-w-204 space-y-4">
      <DevLogin />
      <EmailLogin />
    </div>
  )
}
