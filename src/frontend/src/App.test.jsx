import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App.jsx'
import { FAMILIES, RUN, mockFetch } from './test/mockFetch.js'

// The tabs themselves are tested in tabs/*.test.jsx; here every data call just returns empty.
function mockApi(overrides = {}) {
  return mockFetch({
    'GET /families': FAMILIES,
    'GET /runs/latest': RUN,
    'GET /families/fam-a/memories': [],
    'GET /families/fam-a/people': [],
    'GET /families/fam-b/memories': [],
    'GET /families/fam-b/people': [],
    'GET /families/fam-a/baseline/next-cue': { status: 404, body: { detail: 'none' } },
    ...overrides,
  })
}

const nav = () => screen.getByRole('navigation')
const navItems = () =>
  within(nav())
    .getAllByRole('button')
    .map((b) => b.textContent)

describe('App shell', () => {
  it('opens on Memories in the Family view and lists the family tabs', async () => {
    mockApi()
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Memories' })).toBeInTheDocument()
    expect(navItems()).toEqual(['Upload', 'Review', 'Memories', 'Ask', 'Search'])
    expect(within(nav()).getByRole('button', { name: 'Memories' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('radio', { name: 'Family' })).toBeChecked()
    expect(screen.getByText(/Remembering with/)).toHaveTextContent('Remembering with Ada Test, 2 memories')
  })

  it('switches tabs and remembers the choice', async () => {
    mockApi()
    render(<App />)
    await screen.findByRole('heading', { name: 'Memories' })
    await userEvent.click(within(nav()).getByRole('button', { name: 'Review' }))
    expect(screen.getByRole('heading', { name: 'Review' })).toBeInTheDocument()
    expect(localStorage.getItem('reminisce.tab')).toBe('review')
    expect(localStorage.getItem('reminisce.role')).toBe('family')
  })

  it('switches role to Sessions and shows its tabs', async () => {
    mockApi()
    render(<App />)
    await screen.findByRole('heading', { name: 'Memories' })
    await userEvent.click(screen.getByRole('radio', { name: 'Sessions' }))
    expect(navItems()).toEqual(['Session', 'Progress', 'Schedule'])
    expect(screen.getByRole('heading', { name: 'Remember together' })).toBeInTheDocument()
    expect(localStorage.getItem('reminisce.role')).toBe('sessions')

    await userEvent.click(within(nav()).getByRole('button', { name: 'Schedule' }))
    expect(screen.getByRole('heading', { name: 'Schedule' })).toBeInTheDocument()
    await userEvent.click(within(nav()).getByRole('button', { name: 'Progress' }))
    expect(screen.getByRole('heading', { name: 'Progress' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('radio', { name: 'Family' }))
    expect(screen.getByRole('heading', { name: 'Memories' })).toBeInTheDocument()
  })

  it('restores the stored family and tab, and ignores unknown tabs', async () => {
    mockApi()
    localStorage.setItem('reminisce.family', 'fam-b')
    localStorage.setItem('reminisce.tab', 'ask')
    const { unmount } = render(<App />)
    expect(await screen.findByRole('combobox', { name: 'Family' })).toHaveValue('fam-b')
    expect(screen.getByRole('heading', { name: 'Ask' })).toBeInTheDocument()
    unmount()

    localStorage.setItem('reminisce.tab', 'no-such-tab')
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Memories' })).toBeInTheDocument()
  })

  it('changes family from the switcher', async () => {
    mockApi()
    render(<App />)
    const select = await screen.findByRole('combobox', { name: 'Family' })
    await userEvent.selectOptions(select, 'fam-b')
    expect(localStorage.getItem('reminisce.family')).toBe('fam-b')
    expect(screen.getByText(/Remembering with/)).toHaveTextContent('Ben Other, 1 memory')
  })

  it('falls back to the first family when the stored one is gone', async () => {
    mockApi()
    localStorage.setItem('reminisce.family', 'fam-gone')
    render(<App />)
    expect(await screen.findByRole('combobox', { name: 'Family' })).toHaveValue('fam-a')
  })

  it('opens Upload, Search and Session from the nav', async () => {
    mockApi()
    render(<App />)
    await screen.findByRole('heading', { name: 'Memories' })
    await userEvent.click(within(nav()).getByRole('button', { name: 'Upload' }))
    expect(screen.getByRole('heading', { name: 'Share a memory' })).toBeInTheDocument()
    await userEvent.click(within(nav()).getByRole('button', { name: 'Search' }))
    expect(screen.getByRole('heading', { name: 'Search memories' })).toBeInTheDocument()
  })

  it('shows loading, error and empty states for the family list', async () => {
    mockApi({ 'GET /families': 'pending' })
    const { unmount } = render(<App />)
    expect(screen.getByText('Loading families…')).toBeInTheDocument()
    unmount()

    mockApi({ 'GET /families': { status: 500, body: { detail: 'DB down' } } })
    const second = render(<App />)
    expect(await screen.findByText('DB down')).toBeInTheDocument()
    second.unmount()

    mockApi({ 'GET /families': [] })
    render(<App />)
    expect(await screen.findByText('No families yet')).toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: 'Family' })).not.toBeInTheDocument()
  })

  it('has a skip link and a main landmark', async () => {
    mockApi()
    render(<App />)
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main')
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main')
    expect(await screen.findByText('v-test')).toBeInTheDocument() // footer provenance
  })
})
