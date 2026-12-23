import { useCallback, useEffect, useRef, useState } from 'react'
import { z } from 'zod'

import { apiFetch, inBackground } from '@/lib/api/client'
import type { ApiFailure } from '@/lib/api/result'
import { AskedQuestionSchema, type AskedQuestion } from '@/lib/api/schemas'
import type { Subject } from '@/lib/assistant'

const PATH = '/assistant/questions'
const KEPT = 'cloudpilot-ask' // the last question of this tab and what it was about
const over = (question: AskedQuestion) => question.status === 'DONE' || question.status === 'FAILED'

function kept(): { id: string; key: string } | null {
  try {
    return JSON.parse(sessionStorage.getItem(KEPT) ?? 'null') as { id: string; key: string } | null
  } catch {
    return null
  }
}

function keep(value: { id: string; key: string } | null) {
  try {
    if (value) sessionStorage.setItem(KEPT, JSON.stringify(value))
    else sessionStorage.removeItem(KEPT)
  } catch {
    // a browser that keeps nothing: the conversation ends with the page
  }
}

const pause = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ms)
    signal.addEventListener('abort', () => (clearTimeout(timer), resolve()), { once: true })
  })

/**
 * The conversation. The assistant looks at things only through this page, while it is open: when the
 * panel closes, a question waits, and goes on when it opens again.
 */
export function useQuestions() {
  const [thread, setThread] = useState<AskedQuestion[]>([])
  const [failure, setFailure] = useState<ApiFailure | null>(null)
  const [sending, setSending] = useState(false)
  const life = useRef<AbortController | null>(null)

  const show = (now: AskedQuestion) => setThread((all) => [...all.filter((one) => one.id !== now.id), now])

  const follow = useCallback(async (first: AskedQuestion, signal: AbortSignal) => {
    let now = first
    while (!over(now) && !signal.aborted) {
      const looks = now.status === 'LOOKING'
      const answer = await apiFetch(`${PATH}/${now.id}${looks ? '/go-on' : ''}`, AskedQuestionSchema, {
        method: looks ? 'POST' : 'GET',
        signal: inBackground(signal)
      }).catch(() => null)
      if (!answer || signal.aborted) return
      if (!answer.ok) return setFailure(answer)
      const moved = answer.data.status !== now.status
      now = answer.data
      show(now)
      if (!moved && !over(now)) await pause(looks ? 2000 : 1000, signal)
    }
  }, [])

  useEffect(() => {
    const now = new AbortController()
    life.current = now
    const last = kept()
    if (last)
      void apiFetch(`${PATH}/${last.id}/thread`, z.array(AskedQuestionSchema), { signal: now.signal })
        .then((answer) => {
          if (kept()?.id !== last.id) return // something else was asked meanwhile
          if (!answer.ok) return keep(null) // deleted after a month, or somebody else signed in
          setThread(answer.data)
          const open = answer.data.at(-1)
          if (open) void follow(open, now.signal)
        })
        .catch(() => undefined)
    return () => now.abort()
  }, [follow])

  async function send(text: string, subject: Subject): Promise<boolean> {
    const before = kept()
    const follows = before?.key === subject.key ? before.id : undefined
    setSending(true)
    setFailure(null)
    const answer = await apiFetch(PATH, AskedQuestionSchema, {
      method: 'POST',
      body: { question: text, after: follows, ...subject.body }
    })
    setSending(false)
    if (!answer.ok) {
      setFailure(answer)
      return false
    }
    keep({ id: answer.data.id, key: subject.key })
    if (!follows) setThread([])
    show(answer.data)
    if (life.current) void follow(answer.data, life.current.signal)
    return true
  }

  /** Deletes the conversation at CloudPilot as well. The message to show, or nothing. */
  async function forget(): Promise<string | void> {
    const last = thread.at(-1)
    if (!last) return
    const answer = await apiFetch(`${PATH}/${last.id}/thread`, z.unknown(), { method: 'DELETE' })
    if (!answer.ok) return answer.message
    keep(null)
    setThread([])
    setFailure(null)
  }

  const working = thread.some((question) => !over(question))
  return { thread, failure, busy: sending || working, send, forget }
}
