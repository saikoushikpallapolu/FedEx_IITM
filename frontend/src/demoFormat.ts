export const age = (seconds?: number | null) =>
  seconds == null ? 'Unknown' : seconds.toFixed(1) + 's'
export const clock = (at?: string | null) =>
  at ? new Date(at).toLocaleTimeString('en-GB') : '—'
