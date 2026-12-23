import Link from 'next/link'
import { connection } from 'next/server'
import { Suspense } from 'react'
import { Check, CircleAlert, Minus } from 'lucide-react'

import { ThemeToggle } from '@/components/app/theme'
import { GitHubMark, GitLabMark, Logo } from '@/components/brand/logo'
import { buttonVariants } from '@/components/ui/button'
import { WaysInSchema } from '@/lib/api/schemas'
import { askApi } from '@/lib/api/server'
import { BRAND_FONT } from '@/lib/brand-font'
import { pageOfOurs, START } from '@/lib/return-to'
import { cn } from '@/lib/utils'
import { DevLogin } from './_components/dev-login'
import { EmailLogin } from './_components/email-login'

export const metadata = { title: 'Sign in', robots: { index: false } }

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000'

const ERRORS: Record<string, string> = {
  github_failed: 'GitHub did not confirm who you are. Try again.',
  google_failed: 'Google did not confirm who you are. Try again.',
  google_not_configured: 'Signing in with Google is not set up here.',
  gitlab_failed: 'GitLab did not confirm who you are. Try again.',
  gitlab_not_configured: 'Signing in with GitLab is not set up here.'
}

type Search = Promise<{ error?: string; next?: string }>

/** What each step asks for, so that nobody agrees to more than they read (backend/app/integrations/github.py). */
const NOW = ['Your name and picture', 'Your e-mail address']
const LATER = [
  'Names, branches and commits of the repositories you choose',
  'The files in them, as text, to find out what they need'
]
const NEVER = ['Writing to your code', 'Private code that you may not read yourself']

function List({ items, sign: Sign }: { items: string[]; sign: typeof Check }) {
  return (
    <ul className="mt-2 space-y-1.5">
      {items.map((item) => (
        <li key={item} className="flex gap-2.5 text-sm">
          <Sign className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          {item}
        </li>
      ))}
    </ul>
  )
}

export default async function LoginPage({ searchParams }: { searchParams: Search }) {
  const { error, next } = await searchParams
  const target = pageOfOurs(next)
  return (
    <div className={cn(BRAND_FONT, 'flex min-h-svh flex-col bg-background')}>
      <header className="flex h-16 items-center justify-between gap-4 px-4 sm:px-6">
        <Link href="/" aria-label="CloudPilot, start page">
          <Logo className="h-7" priority />
        </Link>
        <ThemeToggle />
      </header>
      <main
        id="main"
        className="mx-auto grid w-full max-w-5xl flex-1 content-center gap-x-16 gap-y-12 px-4 py-10 sm:px-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]"
      >
        <div className="space-y-6">
          <div className="space-y-3">
            <h1 className="font-brand text-5xl leading-none font-semibold">Sign in to CloudPilot</h1>
            <p className="text-lg text-muted-foreground">
              {target === START
                ? 'An account that you have already says who you are. There is no password to remember.'
                : 'After that you go on to the page you opened.'}
            </p>
          </div>
          {error ? (
            <p role="alert" className="flex items-start gap-2.5 rounded-xl border border-s-4 border-s-destructive p-4 text-sm">
              <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
              {ERRORS[error] ?? 'Signing in did not work. Try again.'}
            </p>
          ) : null}
          {/* a plain link: the API answers with the way to GitHub, which is no page of ours */}
          <a
            href={`${API_URL}/auth/github/login?next=${encodeURIComponent(target)}`}
            className={cn(buttonVariants({ size: 'lg' }), 'h-12 w-full gap-2.5 text-base sm:w-auto sm:px-6')}
          >
            <GitHubMark className="size-5" />
            Continue with GitHub
          </a>
          <Suspense fallback={null}>
            <OtherWays next={target} />
          </Suspense>
          <p className="max-w-md text-sm text-muted-foreground">
            By signing in you accept the{' '}
            <Link href="/terms" className="text-foreground underline underline-offset-4">
              terms of service
            </Link>
            . The{' '}
            <Link href="/privacy" className="text-foreground underline underline-offset-4">
              privacy policy
            </Link>{' '}
            says what we keep, and for how long.
          </p>
          <Suspense fallback={null}>
            <ForDevelopers next={target} />
          </Suspense>
        </div>

        <section aria-labelledby="access" className="h-fit rounded-xl border">
          <h2 id="access" className="border-b px-5 py-4 text-base font-semibold">
            What CloudPilot can see
          </h2>
          <div className="divide-y">
            <div className="p-5">
              <h3 className="text-sm font-semibold">When you sign in now</h3>
              <List items={NOW} sign={Check} />
            </div>
            <div className="p-5">
              <h3 className="text-sm font-semibold">Later, when you connect your code</h3>
              <p className="mt-1 text-sm text-muted-foreground">
                A step of its own: the GitHub App, for the repositories you choose, or your GitLab account.
              </p>
              <List items={LATER} sign={Check} />
            </div>
            <div className="p-5">
              <h3 className="text-sm font-semibold">Never</h3>
              <List items={NEVER} sign={Minus} />
            </div>
          </div>
        </section>
      </main>
    </div>
  )
}

/** GitLab and Google, where this installation knows them. Without an answer, GitHub is enough. */
async function OtherWays({ next }: { next: string }) {
  const ways = await askApi('/auth/ways', WaysInSchema, undefined, 3_000)
  if (!ways.ok) return null
  const query = `next=${encodeURIComponent(next)}`
  const looks = cn(buttonVariants({ variant: 'outline', size: 'lg' }), 'h-12 w-full gap-2.5 text-base sm:w-auto sm:px-6')
  return (
    <div className="flex flex-wrap gap-3 empty:hidden">
      {ways.data.gitlab ? (
        <a href={`${API_URL}/auth/gitlab/login?${query}`} className={looks}>
          <GitLabMark className="size-5" />
          Continue with GitLab
        </a>
      ) : null}
      {ways.data.google ? (
        <a href={`${API_URL}/auth/google/login?${query}`} className={looks}>
          Continue with Google
        </a>
      ) : null}
    </div>
  )
}

/**
 * Developer and e-mail sign-in, for local development and the end-to-end tests only. Read at
 * request time (not inlined at build), so the same image works in every environment; the backend
 * also refuses both endpoints outside development and test.
 */
async function ForDevelopers({ next }: { next: string }) {
  await connection()
  if (process.env.DEV_LOGIN_ENABLED !== 'true') return null
  return (
    <section aria-label="Only for development" className="space-y-6 rounded-xl border border-dashed border-border-strong p-5">
      <DevLogin next={next} />
      <EmailLogin next={next} />
    </section>
  )
}
