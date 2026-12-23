import { loadPage } from '@/lib/load-page'

/**
 * What happens when a session ends while somebody works: every request waits here, one dialog
 * asks, and then all of them go on. Without a dialog on the page, the browser goes to sign in.
 */
type Dialog = { show: () => void; hide: () => void }

let dialog: Dialog | null = null
let waiting: {
  promise: Promise<boolean>
  answer: (signedIn: boolean) => void
} | null = null

/** The dialog of the signed-in pages (components/app/session-dialog.tsx) announces itself. */
export function takeDialog(own: Dialog): () => void {
  dialog = own
  return () => {
    if (dialog === own) dialog = null
  }
}

/** True once the same person is signed in again. */
export function signInAgain(): Promise<boolean> {
  if (!dialog) {
    const { pathname, search } = window.location
    if (pathname !== '/login') loadPage(`/session/ended?next=${encodeURIComponent(pathname + search)}`)
    return Promise.resolve(false)
  }
  if (!waiting) {
    let answer: (signedIn: boolean) => void = () => undefined
    const promise = new Promise<boolean>((resolve) => (answer = resolve))
    waiting = { promise, answer }
    dialog.show()
  }
  return waiting.promise
}

export function answerAll(signedIn: boolean): void {
  waiting?.answer(signedIn)
  waiting = null
  dialog?.hide()
}

/** The small window of the second sign-in tells the pages behind it here. */
export const CHANNEL = 'cloudpilot-session'
