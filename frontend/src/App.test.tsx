import '@testing-library/jest-dom/vitest'
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from './App'

describe('Relay dashboard', () => {
  it('renders the synthetic overview and sample incident', () => {
    render(<App />)
    expect(screen.getByText('Operations overview')).toBeInTheDocument()
    expect(screen.getByText('DEMO / SYNTHETIC DATA')).toBeInTheDocument()
    expect(screen.getByText('I-DEMO-1042')).toBeInTheDocument()
  })

  it('does not present an inconclusive incident as supported', () => {
    render(<App />)
    expect(screen.getAllByText('INCONCLUSIVE').length).toBeGreaterThan(0)
  })
})
