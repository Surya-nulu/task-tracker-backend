// The API speaks UTC ISO strings; <input type="datetime-local"> speaks the user's wall-clock
// time with no offset ("2026-11-28T17:30"). These helpers are the only place that converts.

const pad = (n: number): string => String(n).padStart(2, '0')

/**
 * datetime-local value → UTC ISO string with "Z", e.g. "2026-11-28T17:30" in IST →
 * "2026-11-28T12:00:00.000Z". Returns null for an empty input (the field was left blank).
 */
export function toIsoUtc(localInput: string): string | null {
  if (!localInput) return null
  // A date-time string without an offset is parsed as local time (ECMAScript spec).
  const date = new Date(localInput)
  if (Number.isNaN(date.getTime())) throw new Error(`Invalid datetime-local value: ${localInput}`)
  return date.toISOString()
}

/** UTC ISO string from the API → the user's local date and time, e.g. "28 Nov 2026, 5:30 pm". */
export function formatLocal(iso: string | null | undefined): string {
  if (!iso) return '—'
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(iso),
  )
}

/** "Now + N minutes" as a datetime-local value, for defaults and the `min` attribute. */
export function nowLocalInput(offsetMinutes = 0): string {
  const d = new Date(Date.now() + offsetMinutes * 60_000)
  return (
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` +
    `T${pad(d.getHours())}:${pad(d.getMinutes())}`
  )
}