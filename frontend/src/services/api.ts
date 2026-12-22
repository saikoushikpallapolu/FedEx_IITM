import type { IncidentSummary, InvestigationReport } from '../types'

const demoMode = import.meta.env.VITE_DEMO_MODE !== 'false'
const backendUrl = import.meta.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000'

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${backendUrl}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options?.headers },
  })
  if (!response.ok) throw new Error(`Backend request failed (${response.status})`)
  return response.json() as Promise<T>
}

export const api = {
  isDemoMode: () => demoMode,
  getIncidents: async (fixtures: IncidentSummary[]) =>
    demoMode ? fixtures : request<IncidentSummary[]>('/incidents'),
  getIncident: async (fixtures: IncidentSummary[], id: string) => {
    if (demoMode) return fixtures.find((item) => item.id === id)
    return request<IncidentSummary>(`/incidents/${encodeURIComponent(id)}`)
  },
  getReport: async (id: string) => request<InvestigationReport>(`/investigations/${encodeURIComponent(id)}/report`),
  startInvestigation: (id: string) =>
    request<InvestigationReport>(`/investigations/${encodeURIComponent(id)}/start`, { method: 'POST' }),
  getTrace: (id: string) =>
    request<unknown[]>(`/investigations/${encodeURIComponent(id)}/trace`),
  submitReview: (id: string, body: { decision: string; note: string }) =>
    request<unknown>(`/incidents/${encodeURIComponent(id)}/review`, { method: 'POST', body: JSON.stringify(body) }),
}
