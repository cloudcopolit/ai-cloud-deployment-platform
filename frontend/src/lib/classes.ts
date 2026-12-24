/**
 * Joins class names. `cn` also settles which of two wins, with a table of 10 KB: worth it for shared
 * parts that are restyled from outside, and not for the public pages, which load without it.
 */
export const classes = (...names: (string | false | null | undefined)[]) => names.filter(Boolean).join(' ')
