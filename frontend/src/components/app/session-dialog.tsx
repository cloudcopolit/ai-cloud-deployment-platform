'use client'

import { useCallback, useEffect, useState } from 'react'
import { AlertDialog } from 'radix-ui'

import { Button } from '@/components/ui/button'
import { answerAll, CHANNEL, takeDialog } from '@/lib/session-gate'
import { UserSchema } from '@/lib/validations/auth'
import { loadPage } from '@/lib/load-page'
import { useText } from '#text'

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000'

async function whoIsHere(): Promise<string | null> {
  try {
    const answer = await fetch(`${API_URL}/auth/me`, {
      credentials: 'include',
      cache: 'no-store'
    })
    const user = UserSchema.safeParse(await answer.json())
    return user.success ? user.data.id : null
  } catch {
    return null
  }
}

/**
 * The session ended while a page was open. The page stays as it is, with everything somebody wrote,
 * and the requests that failed go on after the same person has signed in again.
 */
export function SessionDialog({ userId }: { userId: string }) {
  const t = useText()
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState<'' | 'You are not signed in yet.'>('')

  useEffect(() => takeDialog({ show: () => setOpen(true), hide: () => setOpen(false) }), [])

  const goOn = useCallback(async () => {
    const id = await whoIsHere()
    if (id === userId) return answerAll(true)
    // somebody else: nothing on this page belongs to them
    if (id) return loadPage('/dashboard')
    setNote('You are not signed in yet.')
  }, [userId])

  useEffect(() => {
    if (!open) return
    const channel = new BroadcastChannel(CHANNEL)
    channel.onmessage = () => void goOn()
    return () => channel.close()
  }, [open, goOn])

  function signIn() {
    setNote('')
    window.open(`/session/ended?next=${encodeURIComponent('/signed-in')}`, 'cloudpilot-sign-in', 'popup,width=520,height=720')
  }

  return (
    <AlertDialog.Root open={open}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <AlertDialog.Content className="fixed top-1/2 left-1/2 z-50 grid w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 gap-4 rounded-xl border bg-popover p-5 text-sm shadow-xl">
          <div className="space-y-2">
            <AlertDialog.Title className="text-base font-semibold">{t('Your session has ended')}</AlertDialog.Title>
            <AlertDialog.Description className="text-muted-foreground">
              {t(
                'It ends after an hour without activity, and after twelve hours in any case. What you wrote stays on this page, and what you just did is done after you sign in again.'
              )}
            </AlertDialog.Description>
          </div>
          <p role="status" className="empty:hidden">
            {note ? t(note) : null}
          </p>
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => void goOn()}>
              {t('I signed in already')}
            </Button>
            <AlertDialog.Action asChild>
              <Button
                type="button"
                onClick={(event) => {
                  event.preventDefault()
                  signIn()
                }}
              >
                {t('Sign in again')}
              </Button>
            </AlertDialog.Action>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  )
}
