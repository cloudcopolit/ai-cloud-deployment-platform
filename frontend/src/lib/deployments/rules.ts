import { z } from 'zod'

/* What the forms of an environment accept, said before anything is sent. The API decides. */

const PART = '(25[0-5]|2[0-4]\\d|1\\d\\d|[1-9]?\\d)'
const ADDRESS = new RegExp(`^${PART}(\\.${PART}){3}(/(3[0-2]|[12]?\\d))?$`)

const parts = (text: string) => text.split(/[\s,]+/).filter(Boolean)

/** "203.0.113.7, 198.51.100.0/24" */
export const addressList = z.string().superRefine((text, context) => {
  const wrong = parts(text).find((one) => !ADDRESS.test(one))
  if (wrong) context.addIssue({ code: 'custom', message: `${wrong} is not an IPv4 address or range.` })
})

/** "587, 5432" */
export const portList = z.string().superRefine((text, context) => {
  const wrong = parts(text).find((one) => !/^\d+$/.test(one) || Number(one) < 1 || Number(one) > 65_535)
  if (wrong) context.addIssue({ code: 'custom', message: `${wrong} is not a port. Ports go from 1 to 65535.` })
})

export const portsOf = (text: string): number[] => parts(text).map(Number)

/** Name of a new environment. Nothing means the name that is suggested, when nobody has it yet. */
export const environmentName = (taken: string[], suggested: string) =>
  z.string().superRefine((name, context) => {
    const say = (message: string) => context.addIssue({ code: 'custom', message })
    if (!name)
      return taken.includes(suggested) ? say(`There is one called ${suggested} already. Give this one a name.`) : undefined
    if (!/^[a-z][a-z0-9-]{0,18}[a-z0-9]$/.test(name))
      return say('2 to 20 small letters, numbers and dashes. It starts with a letter and does not end with a dash.')
    if (taken.includes(name)) say(`There is one called ${name} already.`)
  })

/** An image that cannot change under its name. */
export const pinnedImage = z
  .string()
  .trim()
  .refine((text) => !text || /^.+@sha256:[0-9a-f]{64}$/.test(text), 'It has to end in @sha256: and 64 hex characters.')
