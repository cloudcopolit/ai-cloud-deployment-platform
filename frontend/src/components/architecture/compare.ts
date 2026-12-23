import type { Criterion, CriterionId, DesignOption } from '@/lib/api/schemas'

export type Weights = Partial<Record<CriterionId, number>>

export const WEIGHT_WORDS = ['Does not matter', 'Matters a little', 'Matters', 'Matters most']

export function weightsOf(criteria: Criterion[]): Weights {
  return Object.fromEntries(criteria.map((criterion) => [criterion.id, criterion.weight]))
}

/** Percent of the points an option could get, weighted. The API uses the same formula. */
export function suits(option: DesignOption, weights: Weights): number {
  const most = 5 * Object.values(weights).reduce((sum, weight) => sum + weight, 0)
  if (most === 0) return 0
  const got = option.scores.reduce((sum, score) => sum + (weights[score.criterion] ?? 0) * score.points, 0)
  return Math.round((100 * got) / most)
}

/** The best first; equal ones stay in the order they came in. */
export function ranked(options: DesignOption[], weights: Weights): { option: DesignOption; percent: number }[] {
  return options
    .map((option) => ({ option, percent: suits(option, weights) }))
    .sort((a, b) => b.percent - a.percent)
}
