// @vitest-environment jsdom
// The shared loading / error / empty states and the Async switch every data view uses.
import '@testing-library/jest-dom/vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Async } from './States.jsx'

const result = (over) => ({ data: null, error: null, loading: false, reload: vi.fn(), ...over })
const renderAsync = (r) =>
  render(
    <Async result={r} loadingLabel="Loading families…" emptyTitle="No families yet" empty="Run make run.">
      {(data) => <p>{data.length} families</p>}
    </Async>,
  )

afterEach(cleanup)

describe('Async', () => {
  it('announces loading as a status', () => {
    renderAsync(result({ loading: true }))
    expect(screen.getByRole('status')).toHaveTextContent('Loading families…')
  })

  it('shows the error as an alert with a retry that reloads', async () => {
    const r = result({ error: new Error('Could not reach the server.') })
    renderAsync(r)
    expect(screen.getByRole('alert')).toHaveTextContent('Could not reach the server.')
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(r.reload).toHaveBeenCalledOnce()
  })

  it('shows the empty state for an empty list', () => {
    renderAsync(result({ data: [] }))
    expect(screen.getByText('No families yet')).toBeInTheDocument()
  })

  it('renders the children with the data', () => {
    renderAsync(result({ data: [1, 2, 3] }))
    expect(screen.getByText('3 families')).toBeInTheDocument()
  })
})
