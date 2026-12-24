import '@testing-library/jest-dom/vitest'
import { render, screen, fireEvent, cleanup } from '@testing-library/react'
import { it, expect, afterEach } from 'vitest'
import DemoMap from './DemoMap'
import type { Monitor } from './ConnectDatabase'

afterEach(cleanup)
const sample = {
  at: '2026-01-01T10:00:00Z',
  latest: '2026-01-01T09:59:30Z',
  age: 30,
  scanAge: 1,
}
const m: Monitor = {
  id: 'local',
  paused: false,
  overdue: false,
  expires: null,
  seconds: 20,
  attempt: sample.at,
  graph: { nodes: [], edges: [] },
  target: { id: 'test', node: 1, label: 'tracking_updates.published_at' },
  samples: [sample],
  checks: [
    ['Access', 'Login', 'Passed'],
    ['Schema', 'Compare', 'Matched'],
  ],
  reports: [],
  status: 'Late sample',
}

it('distinguishes a late sample from an incident and supports focus and expansion', () => {
  const { container } = render(
    <DemoMap m={m} down={false} investigate={false} />,
  )
  expect(screen.getByRole('button', { name: /Tracking · 30.0s/ })).toHaveClass(
    'risk',
  )
  fireEvent.click(screen.getByRole('button', { name: /Hub scans/ }))
  expect(container.querySelector('.mapnote')).toHaveTextContent('received_at')
  fireEvent.click(screen.getByText('Expand'))
  expect(container.querySelector('.network')).toHaveClass('big')
  fireEvent.keyDown(window, { key: 'Escape' })
  expect(container.querySelector('.network')).not.toHaveClass('big')
})

it('highlights late output without claiming a confirmed cause and suppresses live state offline', () => {
  const incident: Monitor = {
    ...m,
    status: 'Stale output',
    reports: [
      {
        id: '1',
        opened: sample.at,
        target: m.target,
        checks: m.checks,
        evidence: [sample, sample],
        cause: 'Insufficient evidence',
        action: 'Check logs',
        review: 'Pending',
      },
    ],
  }
  const { rerender } = render(
    <DemoMap m={incident} down={false} investigate={false} />,
  )
  expect(screen.getByRole('button', { name: /Tracking ·/ })).toHaveClass(
    'origin',
  )
  rerender(<DemoMap m={incident} down={false} investigate />)
  expect(
    screen.getByRole('button', { name: /Root cause · Unverified/ }),
  ).toBeVisible()
  rerender(<DemoMap m={incident} down investigate={false} />)
  expect(screen.getByRole('button', { name: /Tracking ·/ })).toHaveClass('idle')
})
it('uses approved table and column names without simulated dependencies', () => {
  const connected: Monitor = {
    ...m,
    target: { node: 42, id: 'ts', label: 'public.orders.updated_at' },
    graph: {
      nodes: [
        {
          id: 42,
          name: 'orders',
          kind: 'r',
          schema: 'public',
          columns: [
            {
              id: 'ts',
              name: 'updated_at',
              type: 'timestamptz',
              primary: false,
              indexed: true,
            },
          ],
        },
      ],
      edges: [],
    },
  }
  const { rerender } = render(
    <DemoMap m={connected} connected down={false} investigate={false} />,
  )
  expect(
    screen.getByRole('button', { name: /orders · 1 column/ }),
  ).toBeVisible()
  expect(screen.getByRole('button', { name: /updated_at · 30.0s/ })).toBeVisible()
  expect(screen.queryByText('Hub scans')).toBeNull()
  rerender(<DemoMap m={connected} connected down={false} investigate />)
  expect(screen.queryByText('Scan age')).toBeNull()
})
