/** How long to wait before the next question: soon while something changes, slower while nothing does. */
export type Pace = { every: number; slowest: number }

export const paceOf = ({ every = 1500, slowest = Math.max(6000, every) }: Partial<Pace> = {}): Pace => ({ every, slowest })

type Heard = { at: number; data: unknown; wait: number }

/** One for each live question. `next` may be asked often; only a new answer changes what it says. */
export function makePace() {
  let heard: Heard | null = null
  return {
    next({ every, slowest }: Pace, answer: { at: number; data: unknown }): number {
      if (!heard) heard = { ...answer, wait: every }
      else if (answer.at !== heard.at) {
        const news = answer.data !== heard.data
        heard = { ...answer, wait: news ? every : Math.min(slowest, Math.round(heard.wait * 1.5)) }
      }
      return Math.min(slowest, Math.max(every, heard.wait))
    }
  }
}
