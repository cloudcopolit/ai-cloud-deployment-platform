export const START = '/dashboard'

const OURS =
  /^\/(?:dashboard|projects|agents|aws|servers|account|team|invite|connect-app|signed-in)(?:\/[\w\-./%]*)?(?:\?[\w\-.=&%]*)?$/

/** Where to go after signing in: only a page of ours. The API checks the same way
 *  (backend/app/modules/auth/return_to.py). */
export function pageOfOurs(path: string | null | undefined): string {
  return path && path.length <= 500 && OURS.test(path) ? path : START
}
