import '@testing-library/jest-dom/vitest'
import { render, screen, fireEvent, cleanup } from '@testing-library/react'
import { it, expect, vi, afterEach } from 'vitest'
import Workspace from './Workspace'
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})
it('shows a retryable error without substituting a sample for a failed connection', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(Error()))
  render(<Workspace />)
  expect(await screen.findByRole('alert')).toHaveTextContent('could not load')
  expect(screen.queryByText(/I-DEMO/)).toBeNull()
})
it('starts a selected investigation, shows the returned report and retrieves history', async () => {
  vi.stubGlobal('scrollTo', vi.fn())
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  const result = {
    id: 'INC-TEST1',
    created_at: '2026-12-23T10:01:02Z',
    source: 'Simulation',
    alert: {
      site: 'MEM',
      signal: 'tracking_lag',
      threshold_min: 5,
      component: 'tracking-view',
    },
    status: 'Inconclusive',
    severity: 'High',
    lag: 14,
    affected_updates: 725,
    usage: {
      elapsed_ms: 12,
      rounds: 3,
      tool_calls: 9,
      model_calls: 0,
      tokens: 0,
      mode: 'Offline',
      models: [],
    },
    graph: { edges: [] },
    trace: [],
    tools: [],
    proofs: [],
    evidence: [],
    root_causes: [],
    hypotheses: [],
    warnings: [],
    missing: ['Quota audit denied'],
    unexplained: ['Throttling detected'],
    failure_domains: ['API'],
  }
  const spy = vi.fn(async (url: string) => ({
    ok: true,
    json: async () =>
      url.endsWith('/line') ? {phase:'Healthy', trend:[],events:[],causes:[],origins:[],choices:{quota:'Quota'},pending:0,site:'MEM',lag:0,published:0,load:0} : url.endsWith('config')
        ? {
            gemini: false,
            scenarios: { quota: ['Quota change', 'API', 'Run throttling'] },
            hubs: { MEM: 'Memphis' },
            books: [],
          }
        : url.endsWith('runs')
          ? []
          : result,
  }))
  vi.stubGlobal('fetch', spy)
  render(<Workspace />)
  fireEvent.click(await screen.findByText('Snapshot lab'))
  fireEvent.click(screen.getByLabelText(/Hide quota history/))
  fireEvent.click(screen.getByText('Run investigation'))
  expect(await screen.findByText('Root cause still open')).toBeVisible()
  expect(spy).toHaveBeenCalledWith(
    '/api/simulate',
    expect.objectContaining({
      body: expect.stringContaining('"withhold":true'),
    }),
  )
  expect(screen.getByText('Quota audit denied')).toBeVisible()
  fireEvent.click(screen.getByText('Run history'))
  fireEvent.click(screen.getByText('Shipment tracking delay'))
  expect(await screen.findByText('INC-TEST1')).toBeVisible()
  expect(spy).toHaveBeenCalledWith('/api/runs/INC-TEST1', {})
})
