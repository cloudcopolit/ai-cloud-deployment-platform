export type DiffLine = { kind: 'same' | 'added' | 'removed'; text: string; before: number | null; after: number | null }

/** Compares two texts line by line (longest common subsequence). For files of a few hundred lines. */
export function diffLines(before: string, after: string): DiffLine[] {
  const a = before.split('\n')
  const b = after.split('\n')
  const length = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1))
  const at = (i: number, j: number) => length[i]?.[j] ?? 0
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      length[i]![j] = a[i] === b[j] ? at(i + 1, j + 1) + 1 : Math.max(at(i + 1, j), at(i, j + 1))

  const lines: DiffLine[] = []
  let [i, j] = [0, 0]
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      lines.push({ kind: 'same', text: a[i] ?? '', before: ++i, after: ++j })
    } else if (j >= b.length || (i < a.length && at(i + 1, j) >= at(i, j + 1))) {
      lines.push({ kind: 'removed', text: a[i] ?? '', before: ++i, after: null })
    } else {
      lines.push({ kind: 'added', text: b[j] ?? '', before: null, after: ++j })
    }
  }
  return lines
}

export type Hunk = { lines: DiffLine[]; skipped: number }

/** Only what changed, with some lines around it; `skipped` equal lines stand before each part. */
export function hunks(lines: DiffLine[], around = 3): Hunk[] {
  const near = lines.map((_, i) => lines.slice(Math.max(0, i - around), i + around + 1).some((line) => line.kind !== 'same'))
  const found: Hunk[] = []
  let skipped = 0
  lines.forEach((line, i) => {
    if (!near[i]) {
      skipped++
      return
    }
    const last = found.at(-1)
    if (!last || skipped) found.push({ lines: [line], skipped })
    else last.lines.push(line)
    skipped = 0
  })
  return found
}
