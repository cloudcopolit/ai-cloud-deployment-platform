import 'server-only'

import { StatusSchema, type Announcement, type Status } from '@/lib/api/schemas'
import { askApi } from '@/lib/api/server'

const DAY = 24 * 3600_000

/** For the line on top of every page. The API keeps the answer for some seconds; nobody waits long. */
export async function statusForPages(): Promise<Status | null> {
  const answer = await askApi('/status', StatusSchema, undefined, 2_000)
  return answer.ok ? answer.data : null
}

/** What goes on now, and maintenance that begins within a day. */
export function worthALine(status: Status, now: number): Announcement[] {
  return [...status.now, ...status.planned.filter((one) => Date.parse(one.starts_at) - now < DAY)]
}
