import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import ReviewTab from './ReviewTab.jsx'
import UploadTab from './UploadTab.jsx'
import { ToastProvider } from '../components/Toast.jsx'
import { PEOPLE, mockFetch } from '../test/mockFetch.js'

const QUEUE = {
  unverified_facts: [
    { id: 'f1', event_id: 'e1', event_title: 'Picnic by the lake', field: 'detail', value: 'a red blanket', source: 'vlm', media_item_id: 'm1', latest_review: null },
    { id: 'f2', event_id: 'e1', event_title: 'Picnic by the lake', field: 'place', value: 'Lake Town', source: 'transcript', media_item_id: 'm2', latest_review: { decision: 'reject', reviewer_person_id: 'p2' } },
  ],
  duplicate_candidates: [
    { id: 'c1', similarity: 0.9, signals: {}, event_a: 'e1', title_a: 'Picnic by the lake', date_a: '1958', place_a: 'Lake Town', event_b: 'e2', title_b: 'Lake day', date_b: '1959', place_b: null },
  ],
  conflicts: [
    { conflict_group: 'g1', event_id: 'e1', event_title: 'Picnic by the lake', field: 'date', facts: [{ id: 'f3', value: '1958', source_person_name: 'Cy Test' }, { id: 'f4', value: '1959', source_person_name: null }] },
  ],
  people_to_confirm: [{ id: 'p3', canonical_name: 'Aunt Dee', aliases: [] }],
  recently_confirmed: [
    { id: 'f5', event_id: 'e1', event_title: 'Picnic by the lake', field: 'place', value: 'Pine Lake', source: 'vlm', latest_review: { decision: 'confirm', reviewer_person_id: 'p2' } },
  ],
}
const EMPTY = { unverified_facts: [], duplicate_candidates: [], conflicts: [], people_to_confirm: [] }
const FLAGS = [{ id: 'mf1', media_item_id: 'm1', event_id: 'e1', event_title: 'Picnic by the lake', kind: 'media_mismatch', score: 0.2, status: 'pending' }]

const renderTab = () =>
  render(
    <ToastProvider>
      <ReviewTab familyId="f" />
    </ToastProvider>,
  )

function routes(extra = {}) {
  return {
    'GET /families/f/review': QUEUE,
    'GET /families/f/people': PEOPLE,
    'GET /families/f/media-flags': FLAGS,
    ...extra,
  }
}

const article = (name) => screen.getByRole('article', { name })

beforeEach(() => localStorage.clear())
afterEach(() => localStorage.clear())

describe('ReviewTab', () => {
  it('shows a loading state, then an error with retry', async () => {
    mockFetch(routes({ 'GET /families/f/review': 'pending' }))
    const { unmount } = renderTab()
    expect(screen.getByText('Gathering things to review…')).toBeInTheDocument()
    unmount()
    const fetch = mockFetch(routes({ 'GET /families/f/review': { status: 500, body: { detail: 'Server unavailable' } } }))
    renderTab()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Server unavailable')
    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(fetch.mock.calls.filter(([u]) => u.endsWith('/review'))).toHaveLength(2))
  })

  it('says when there is nothing to review', async () => {
    mockFetch(routes({ 'GET /families/f/review': EMPTY, 'GET /families/f/media-flags': [] }))
    renderTab()
    expect(await screen.findByText('Nothing to review')).toBeInTheDocument()
  })

  it('lists every kind of item, and offers only non-focal, known people as reviewers', async () => {
    mockFetch(routes())
    renderTab()
    expect(await screen.findByText(/The photo model thinks/)).toHaveTextContent('a red blanket')
    expect(screen.getByText(/The voice note transcript mentions/)).toBeInTheDocument()
    expect(screen.getByText('Marked not right')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Might these be the same memory?' })).toBeInTheDocument()
    expect(screen.getByText('Lake day')).toBeInTheDocument()
    expect(screen.getByText('This voice note may not be about this photo.')).toBeInTheDocument()
    expect(screen.getByAltText('The uploaded photo')).toHaveAttribute('src', '/api/families/f/media/m1')
    const conflict = screen.getByRole('heading', { name: 'Where the family remembers differently' })
    expect(conflict).toBeInTheDocument()
    const disagreement = article(/Picnic by the lake: when/)
    expect(within(disagreement).getByText('1959').closest('li')).toHaveTextContent('a family member')
    expect(within(disagreement).queryByRole('button')).not.toBeInTheDocument() // never resolved here
    expect(screen.getByText('Aunt Dee')).toBeInTheDocument()

    const options = within(screen.getByLabelText('Who is reviewing?')).getAllByRole('option')
    expect(options.map((o) => o.textContent)).toEqual(['Choose a family member', 'Cy Test (son)'])
    // No reviewer yet: fact buttons are off; confirming a person needs no reviewer.
    expect(within(article(/a red blanket/)).getByRole('button', { name: 'Confirm' })).toBeDisabled()
    expect(within(article(/Aunt Dee/)).getByRole('button', { name: 'Yes, we know them' })).toBeEnabled()
  })

  it('hides the photo check when the endpoint is missing', async () => {
    mockFetch(routes({ 'GET /families/f/media-flags': { status: 404, body: { detail: 'Not Found' } } }))
    renderTab()
    await screen.findByText(/The photo model thinks/)
    expect(screen.queryByRole('heading', { name: 'Photo and voice note checks' })).not.toBeInTheDocument()
  })

  it('confirms a fact as the chosen reviewer, remembers them, and reloads', async () => {
    const fetch = mockFetch(
      routes({
        'POST /families/f/facts/f1/review': { review_id: 'r1', confirmed_fact_id: 'f9' },
        'POST /families/f/duplicate-candidates/c1/decision': { id: 'c1', status: 'same' },
        'POST /families/f/media-flags/mf1/decision': { id: 'mf1', status: 'ok' },
      }),
    )
    renderTab()
    await userEvent.selectOptions(await screen.findByLabelText('Who is reviewing?'), 'p2')
    expect(localStorage.getItem('reminisce.reviewer.f')).toBe('p2')

    await userEvent.click(within(article(/a red blanket/)).getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByText(/^Confirmed. It is now a verified fact. You can undo it/)).toBeInTheDocument()
    const [, options] = fetch.mock.calls.find(([u]) => u.endsWith('/facts/f1/review'))
    expect(JSON.parse(options.body)).toEqual({ decision: 'confirm', reviewer_person_id: 'p2' })
    const queueLoads = () => fetch.mock.calls.filter(([u, o]) => u.endsWith('/f/review') && !o?.method)
    await waitFor(() => expect(queueLoads()).toHaveLength(2))

    await userEvent.click(within(article(/Lake day/)).getByRole('button', { name: 'Same memory' }))
    const pair = fetch.mock.calls.find(([u]) => u.endsWith('/c1/decision'))
    expect(JSON.parse(pair[1].body)).toEqual({ decision: 'same', decided_by: 'Cy Test' })

    await userEvent.click(within(article(/may not be about/)).getByRole('button', { name: 'Looks right' }))
    const flag = await waitFor(() => fetch.mock.calls.find(([u]) => u.endsWith('/mf1/decision')))
    expect(JSON.parse(flag[1].body)).toEqual({ decision: 'ok' })
  })

  it('lets the reviewer undo their own confirmation or rejection', async () => {
    const fetch = mockFetch(
      routes({
        'POST /families/f/facts/f5/review/undo': { undone_decision: 'confirm' },
        'POST /families/f/facts/f2/review/undo': { undone_decision: 'reject' },
      }),
    )
    renderTab()
    const recent = await screen.findByRole('heading', { name: 'Recently confirmed' })
    expect(recent).toBeInTheDocument()
    expect(article(/Pine Lake/)).toHaveTextContent('confirmed by Cy Test')
    // Nobody chosen yet: no undo, since only the person who decided can undo.
    expect(within(article(/Pine Lake/)).queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument()

    await userEvent.selectOptions(screen.getByLabelText('Who is reviewing?'), 'p2')
    await userEvent.click(within(article(/Pine Lake/)).getByRole('button', { name: 'Undo' }))
    expect(await screen.findByText('Undone. The detail is back to review.')).toBeInTheDocument()
    const [, options] = fetch.mock.calls.find(([u]) => u.endsWith('/facts/f5/review/undo'))
    expect(JSON.parse(options.body)).toEqual({ reviewer_person_id: 'p2' })

    expect(within(article(/a red blanket/)).queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument()
    await userEvent.click(within(article(/Lake Town/)).getByRole('button', { name: 'Undo' }))
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => u.endsWith('/facts/f2/review/undo'))).toBe(true))
  })

  it('merges an unknown name into someone already listed', async () => {
    const fetch = mockFetch(routes({ 'POST /families/f/people/p3/merge': { id: 'p2', canonical_name: 'Cy Test' } }))
    renderTab()
    const card = await screen.findByRole('article', { name: 'Aunt Dee' })
    expect(within(card).queryByRole('button', { name: /Same person/ })).not.toBeInTheDocument()
    await userEvent.selectOptions(within(card).getByLabelText('Or is this someone already listed?'), 'p2')
    await userEvent.click(within(card).getByRole('button', { name: 'Same person as Cy Test' }))
    expect(await screen.findByText('Aunt Dee is now another name for Cy Test.')).toBeInTheDocument()
    const [, options] = fetch.mock.calls.find(([u]) => u.endsWith('/people/p3/merge'))
    expect(JSON.parse(options.body)).toEqual({ into_person_id: 'p2' })
  })

  it('restores the last reviewer for the family', async () => {
    localStorage.setItem('reminisce.reviewer.f', 'p2')
    mockFetch(routes())
    renderTab()
    await waitFor(() => expect(screen.getByLabelText('Who is reviewing?')).toHaveValue('p2'))
    expect(within(article(/a red blanket/)).getByRole('button', { name: 'Not right' })).toBeEnabled()
  })

  it('turns read-only with a friendly notice in the public demo', async () => {
    localStorage.setItem('reminisce.reviewer.f', 'p2')
    mockFetch(
      routes({
        'POST /families/f/facts/f1/review': { status: 403, body: { detail: 'This is the public demo: adding or changing data is turned off.' } },
      }),
    )
    renderTab()
    await waitFor(() => expect(screen.getByLabelText('Who is reviewing?')).toHaveValue('p2'))
    await userEvent.click(within(article(/a red blanket/)).getByRole('button', { name: 'Not sure' }))
    expect(await screen.findByText(/public demo/)).toBeInTheDocument()
    expect(within(article(/a red blanket/)).getByRole('button', { name: 'Confirm' })).toBeDisabled()
    expect(within(article(/Aunt Dee/)).getByRole('button', { name: 'Yes, we know them' })).toBeDisabled()
  })

  it('a person confirmed here becomes a reviewer at once', async () => {
    let people = PEOPLE
    mockFetch(
      routes({
        'GET /families/f/people': () => people,
        'POST /families/f/people/p3/confirm': () => {
          people = PEOPLE.map((p) => (p.id === 'p3' ? { ...p, needs_confirmation: false } : p))
          return { id: 'p3' }
        },
      }),
    )
    renderTab()
    const select = await screen.findByLabelText('Who is reviewing?')
    await waitFor(() => expect(within(select).queryByRole('option', { name: /Cy Test/ })).toBeInTheDocument())
    expect(within(select).queryByRole('option', { name: /Aunt Dee/ })).not.toBeInTheDocument()
    await userEvent.click(await screen.findByRole('button', { name: 'Yes, we know them' }))
    await waitFor(() => expect(within(select).getByRole('option', { name: /Aunt Dee/ })).toBeInTheDocument())
  })

  it('shows other errors as a toast and keeps the buttons usable', async () => {
    localStorage.setItem('reminisce.reviewer.f', 'p2')
    mockFetch(routes({ 'POST /families/f/people/p3/confirm': { status: 500, body: { detail: 'Server unavailable' } } }))
    renderTab()
    await userEvent.click(await screen.findByRole('button', { name: 'Yes, we know them' }))
    expect(await screen.findByText('Server unavailable')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Yes, we know them' })).toBeEnabled()
  })
})

describe('UploadTab consent', () => {
  const photo = new File(['p'], 'photo.jpg', { type: 'image/jpeg' })

  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => 'blob:test/1')
    URL.revokeObjectURL = vi.fn()
  })
  afterEach(() => {
    delete URL.createObjectURL
    delete URL.revokeObjectURL
  })

  it('needs the store-and-use permission; outside AI is a separate, optional choice', async () => {
    const fetch = mockFetch({
      'GET /families/f/people': [],
      'POST /families/f/uploads': { media_item_id: 'm1', duplicate: false },
      'GET /families/f/media/m1/status': { status: 'pending' },
    })
    render(<UploadTab familyId="f" onViewGraph={() => {}} />)
    await userEvent.upload(screen.getByLabelText('Photo'), photo)
    const store = screen.getByRole('checkbox', { name: /Keep and use this memory/ })
    const external = screen.getByRole('checkbox', { name: /outside AI services/ })
    expect(store).toBeRequired()
    expect(external).not.toBeRequired()
    expect(screen.getByRole('button', { name: 'Add to the family memories' })).toBeDisabled()
    expect(screen.getByText(/Tick “Keep and use this memory”/)).toBeInTheDocument()

    await userEvent.click(store)
    await userEvent.click(external)
    await userEvent.type(screen.getByLabelText('Your name'), 'Cy')
    await userEvent.type(screen.getByLabelText('What is this memory?'), 'x')
    fireEvent.submit(document.querySelector('form'))
    await screen.findByText(/nothing is lost/)
    const body = fetch.mock.calls.find(([u]) => u.endsWith('/uploads'))[1].body
    expect(body.get('consent_store')).toBe('true')
    expect(body.get('consent_external_models')).toBe('true')
  })

  it('explains a consent refusal from the server in plain words', async () => {
    mockFetch({
      'GET /families/f/people': [],
      'POST /families/f/uploads': { status: 400, body: { detail: 'consent to store and process this upload is required' } },
    })
    render(<UploadTab familyId="f" onViewGraph={() => {}} />)
    await userEvent.upload(screen.getByLabelText('Photo'), photo)
    fireEvent.submit(document.querySelector('form'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Nothing was saved: please tick')
  })
})
