export type Step = { up_to_usd: number | null; percent: number }

/** "10% to 1000, 7% to 10000, 5%": one line for the steps of our share of AWS. */
export function stepsText(steps: Step[]): string {
  return steps.map((step) => `${step.percent}%${step.up_to_usd === null ? '' : ` to ${step.up_to_usd}`}`).join(', ')
}

/** The same line, read again; null when it cannot be read. */
export function stepsFrom(text: string): Step[] | null {
  const steps: Step[] = []
  for (const part of text.split(',')) {
    const found = /^\s*(\d+(?:\.\d+)?)\s*%?(?:\s*to\s*\$?(\d+(?:\.\d+)?))?\s*$/.exec(part)
    if (!found) return null
    steps.push({ percent: Number(found[1]), up_to_usd: found[2] === undefined ? null : Number(found[2]) })
  }
  const last = steps.at(-1)
  return last && last.up_to_usd === null && steps.slice(0, -1).every((step) => step.up_to_usd !== null) ? steps : null
}
