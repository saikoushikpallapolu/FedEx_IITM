import type { Visit } from './AgentFlow'

export function nowChecking(visits: Visit[], phase: string) {
  const v = visits.at(-1)
  if (phase === 'Interrupted')
    return 'Investigation interrupted. Review the last completed checks.'
  if (!v)
    return phase === 'Monitoring'
      ? 'Monitoring tracking lag while scans enter the queue.'
      : 'Waiting for a tracking alert'
  if (v.verdict)
    return [
      v.verdict,
      ...(v.causes ?? []),
      ...(v.missing ?? []).slice(0, 1),
    ].join(' · ')
  if (v.reviewing)
    return (
      'Verifying whether ' + v.reviewing[0].toLowerCase() + v.reviewing.slice(1)
    )
  if (v.checks?.length)
    return (
      (v.status === 'running' ? 'Reading ' : 'Checked ') +
      v.checks.map((c) => c.label.toLowerCase()).join(', ')
    )
  if (v.node === 'hypothesize')
    return [
      ...(v.signals ?? []),
      v.status === 'running'
        ? 'Comparing possible causes…'
        : 'Possible causes selected',
    ].join(' · ')
  if (v.node === 'plan' && !v.decision)
    return (
      v.steps?.find((s) => s.step === 'Plan next checks')?.detail ||
      'Prioritizing checks that separate the remaining causes.'
    )
  return v.decision || v.steps?.at(-1)?.detail || v.node.replaceAll('_', ' ')
}

