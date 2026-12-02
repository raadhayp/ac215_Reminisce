// Small formatting helpers shared by the Progress and Schedule views. Wording talks about
// practice and recall support only.

/** 0.4167 -> "42%" (an em dash when there is no value yet). */
export const pct = (x) => (x == null ? '—' : `${Math.round(x * 100)}%`)

/** "1 memory", "2 memories". */
export const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** A short local date ("26 Nov"), with the year when it is not this year. */
export function shortDate(value) {
  if (!value) return '—'
  const d = new Date(value)
  const sameYear = d.getFullYear() === new Date().getFullYear()
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', ...(sameYear ? {} : { year: 'numeric' }) })
}

/** A plan's date and time ("Thu 4 Dec, 15:00"). */
export const dateTime = (value) =>
  new Date(value).toLocaleString(undefined, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

/** A date-only ISO string ("2026-12-03") as a weekday and date, read in local time. */
export const dayLabel = (iso) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })

/** How one cue went, in plain words. */
export function outcomeLabel(outcome, hintLevel) {
  if (outcome === 'unaided') return 'On their own'
  if (outcome === 'hinted') return `With hint ${hintLevel}`
  if (outcome === 'missed' || outcome === 'incorrect') return 'Not this time'
  return 'Not recorded'
}

/**
 * When a memory was last practised. `since` counts like the policy: 1 = in the latest
 * session, null = never.
 */
export function practisedAgo(since) {
  if (since == null) return 'Not practised yet'
  if (since === 1) return 'Practised in the latest session'
  return `Practised ${plural(since - 1, 'session')} ago`
}
