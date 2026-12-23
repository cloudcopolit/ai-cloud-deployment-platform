/** The key of an invitation, kept in this tab while somebody signs in. It came behind the "#" of
 *  the link, which no server sees; it leaves the tab only when the person opens the invitation. */
const NAME = 'cloudpilot.invitation'

export function rememberInvitation(key: string): void {
  try {
    sessionStorage.setItem(NAME, key)
  } catch {
    // storage is off: the link still works for somebody who is signed in
  }
}

export function rememberedInvitation(): string | null {
  try {
    return sessionStorage.getItem(NAME)
  } catch {
    return null
  }
}

export function forgetInvitation(): void {
  try {
    sessionStorage.removeItem(NAME)
  } catch {
    // nothing was kept
  }
}
