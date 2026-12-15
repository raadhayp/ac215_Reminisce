import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import GraphTab from './GraphTab.jsx'
import SearchTab from './SearchTab.jsx'
import SessionTab from './SessionTab.jsx'
import UploadTab, { POLL_LIMIT_MS } from './UploadTab.jsx'
import { ToastProvider } from '../components/Toast.jsx'
import { MEMORY, PEOPLE, mockFetch } from '../test/mockFetch.js'

const ERR = { status: 500, body: { detail: 'Server unavailable' } }

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => 'blob:test/1')
  URL.revokeObjectURL = vi.fn()
})
afterEach(() => {
  delete URL.createObjectURL
  delete URL.revokeObjectURL
})

describe('GraphTab (Memories)', () => {
  it('shows a skeleton while loading', () => {
    mockFetch({ 'GET /families/f/memories': 'pending', 'GET /families/f/people': 'pending' })
    render(<GraphTab familyId="f" />)
    expect(screen.getByText('Gathering memories…')).toBeInTheDocument()
    expect(screen.getAllByTestId('skeleton').length).toBeGreaterThan(0)
  })

  it('shows an error with retry', async () => {
    const fetch = mockFetch({ 'GET /families/f/memories': ERR, 'GET /families/f/people': ERR })
    render(<GraphTab familyId="f" />)
    const alerts = await screen.findAllByRole('alert')
    expect(alerts[0]).toHaveTextContent('Server unavailable')
    await userEvent.click(within(alerts[0]).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(fetch.mock.calls.filter(([u]) => u.endsWith('/memories'))).toHaveLength(2))
  })

  it('shows the empty state', async () => {
    mockFetch({ 'GET /families/f/memories': [], 'GET /families/f/people': [] })
    render(<GraphTab familyId="f" />)
    expect(await screen.findByText('No memories yet')).toBeInTheDocument()
    expect(screen.getByText('No people yet')).toBeInTheDocument()
  })

  it('does not say "in 0 memories" for a person not in any memory yet', async () => {
    const newcomer = { ...PEOPLE[2], id: 'p4', canonical_name: 'New Uploader', memories: 0 }
    mockFetch({ 'GET /families/f/memories': [MEMORY], 'GET /families/f/people': [...PEOPLE, newcomer] })
    render(<GraphTab familyId="f" />)
    expect(await screen.findByText('not in any memory yet')).toBeInTheDocument()
    expect(screen.getByText('in 1 memory')).toBeInTheDocument()
    expect(screen.queryByText(/in 0 memories/)).not.toBeInTheDocument()
  })

  it('lists memories and people, and opens a memory in a sheet', async () => {
    mockFetch({ 'GET /families/f/memories': [MEMORY], 'GET /families/f/people': PEOPLE })
    render(<GraphTab familyId="f" />)
    const card = await screen.findByRole('button', { name: /Picnic by the lake/ })
    expect(card).toHaveTextContent('Childhood, Jul 1958')
    expect(within(card).getByTitle('Verified')).toHaveTextContent('1')
    expect(within(card).getByTitle('Family members disagree')).toHaveTextContent('1')
    expect(await screen.findByText('Needs confirmation')).toBeInTheDocument()
    expect(screen.getByText('also called Cyrus')).toBeInTheDocument()

    await userEvent.click(card)
    const sheet = screen.getByRole('dialog', { name: 'Picnic by the lake' })
    expect(within(sheet).getByText('A summer picnic by the lake.')).toBeInTheDocument()
    expect(within(sheet).getByText(/remember the/)).toHaveTextContent('when')
    expect(within(sheet).getByText('a red blanket')).toBeInTheDocument()
    expect(within(sheet).getByText('“We had sandwiches.”')).toBeInTheDocument()
    expect(within(sheet).getByText('low confidence')).toBeInTheDocument()

    await userEvent.click(within(sheet).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('marks a date or place no family member gave as unverified', async () => {
    // MEMORY's place is a verified fact; its date 1958-07 is not (relatives say 1958 or 1959).
    const guessed = { ...MEMORY, id: 'ev2', place: 'Lakeview', approx_date: '1958' } // 1958: in the conflict
    mockFetch({ 'GET /families/f/memories': [MEMORY, guessed], 'GET /families/f/people': PEOPLE })
    render(<GraphTab familyId="f" />)
    const [given, guess] = await screen.findAllByRole('button', { name: /Picnic by the lake/ })
    expect(within(given).getByText('Lake Town')).toHaveTextContent(/^Lake Town$/)
    expect(within(guess).getByText(/Lakeview/)).toHaveTextContent('Lakeview (unverified)')
    expect(given).toHaveTextContent('Jul 1958 (unverified)')
    expect(guess).not.toHaveTextContent('1958 (unverified)')
  })

  it('marks a person no family member named as unverified', async () => {
    const people = [
      { id: 'p1', name: 'Rosa', is_focal: true, needs_confirmation: false, verified: true },
      { id: 'p2', name: 'Sam', is_focal: false, needs_confirmation: false, verified: false },
      { id: 'p3', name: 'Lou', is_focal: false, needs_confirmation: true, verified: true },
    ]
    mockFetch({ 'GET /families/f/memories': [{ ...MEMORY, people }], 'GET /families/f/people': PEOPLE })
    render(<GraphTab familyId="f" />)
    const card = await screen.findByRole('button', { name: /Picnic by the lake/ })
    expect(within(card).getByText('Rosa')).toHaveTextContent(/^Rosa$/)
    expect(within(card).getByText('Sam')).toHaveTextContent('Sam (unverified)')
    expect(within(card).getByText('Lou')).toHaveTextContent(/^Lou \?$/)
  })
})

describe('SearchTab', () => {
  it('starts with the empty prompt', () => {
    mockFetch({})
    render(<SearchTab familyId="f" />)
    expect(screen.getByText('Nothing searched yet')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled()
  })

  it('shows loading, then results with the request sent as before', async () => {
    let resolve
    const fetch = vi.fn(() => new Promise((r) => (resolve = r))) // held open to show the loading state
    vi.stubGlobal('fetch', fetch)
    render(<SearchTab familyId="f" />)
    await userEvent.selectOptions(screen.getByRole('combobox'), '3')
    await userEvent.click(screen.getByRole('button', { name: 'graduation day' }))
    expect(screen.getByRole('status')).toHaveTextContent('Searching…')
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ family_id: 'f', query: 'graduation day', k: 3 })
    resolve({
      ok: true,
      status: 200,
      json: async () => ({
        results: [{ event_id: 'e1', title: 'Picnic', score: 0.81234, chunk_text: 'Picnic text' }],
        embedding_model: 'emb',
        family_id: 'f',
      }),
    })
    expect(await screen.findByRole('heading', { name: 'Picnic' })).toBeInTheDocument()
    expect(screen.getByText('0.812')).toBeInTheDocument()
    expect(screen.getByText(/Embedding model: emb/)).toBeInTheDocument()
  })

  it('shows an error and the no-results state', async () => {
    mockFetch({ 'POST /retrieve': ERR })
    const { unmount } = render(<SearchTab familyId="f" />)
    await userEvent.type(screen.getByRole('searchbox'), 'boats{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent('Server unavailable')
    unmount()

    mockFetch({ 'POST /retrieve': { results: [], embedding_model: 'emb', family_id: 'f' } })
    render(<SearchTab familyId="f" />)
    await userEvent.type(screen.getByRole('searchbox'), 'boats{Enter}')
    expect(await screen.findByText('No memories found')).toBeInTheDocument()
  })
})

const CUE = {
  mode: 'baseline',
  event_id: 'ev1',
  title: 'Picnic by the lake',
  photo_url: '/media/m1',
  position: 1,
  total: 2,
  start_hint_level: 0,
  hints: [
    { level: 0, text: 'Tell me about this photo.' },
    { level: 1, text: 'It was summer.' },
    { level: 2, text: 'By a lake.' },
    { level: 3, text: 'With a red blanket.' },
  ],
}

describe('SessionTab', () => {
  const renderTab = () =>
    render(
      <ToastProvider>
        <SessionTab familyId="f" />
      </ToastProvider>,
    )

  it('starts a session, records an attempt and ends', async () => {
    const fetch = mockFetch({
      'GET /families/f/baseline/next-cue': CUE,
      'POST /families/f/sessions': { id: 's1' },
      'POST /families/f/sessions/s1/attempts': {},
      'POST /families/f/sessions/s1/end': {},
    })
    renderTab()
    await userEvent.click(screen.getByRole('button', { name: 'Start a session' }))
    expect(await screen.findByText('Memory 1 of 2')).toBeInTheDocument()
    expect(screen.getByText('0 memories recorded this session')).toBeInTheDocument()

    const save = screen.getByRole('button', { name: 'Save and continue' })
    expect(save).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Show the next hint' }))
    expect(screen.getByText('It was summer.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('radio', { name: 'Remembered with a hint' }))
    await userEvent.click(screen.getByRole('radio', { name: 'High' }))
    await userEvent.click(save)

    const attempt = fetch.mock.calls.find(([u]) => u.endsWith('/attempts'))
    expect(JSON.parse(attempt[1].body)).toMatchObject({ event_id: 'ev1', hint_level: 1, outcome: 'hinted', resonance: 'high' })
    expect(await screen.findByText('1 memory recorded this session')).toBeInTheDocument()
    expect(screen.getByText('Saved')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'End session' }))
    expect(screen.getByRole('button', { name: 'Start a session' })).toBeInTheDocument()
    expect(screen.getByText('Session ended.').closest('[role=status]')).toHaveTextContent('Session ended. 1 memory recorded: 0 on their own, 1 with a hint, 0 not today.')
  })

  it('uses the adaptive route and shows the model note', async () => {
    mockFetch({
      'GET /families/f/baseline/next-cue': CUE,
      'GET /families/f/adaptive/next-cue': { ...CUE, mode: 'adaptive', p: 0.42, model_version: 'm1', start_hint_level: 1 },
      'POST /families/f/sessions': { id: 's2' },
    })
    renderTab()
    await userEvent.click(screen.getByRole('radio', { name: /Adaptive/ }))
    expect(screen.getByText(/The recall model picks/, { selector: '.banner' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Start a session' }))
    expect(await screen.findByText('42%')).toBeInTheDocument()
    expect(screen.getByText('It was summer.')).toBeInTheDocument()
  })

  it('shows the start error, the cue error and the empty state', async () => {
    mockFetch({ 'GET /families/f/baseline/next-cue': CUE, 'POST /families/f/sessions': ERR })
    const first = renderTab()
    await userEvent.click(screen.getByRole('button', { name: 'Start a session' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Server unavailable')
    first.unmount()

    mockFetch({ 'GET /families/f/baseline/next-cue': ERR, 'POST /families/f/sessions': { id: 's3' } })
    const second = renderTab()
    await userEvent.click(screen.getByRole('button', { name: 'Start a session' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Server unavailable')
    second.unmount()

    mockFetch({ 'GET /families/f/baseline/next-cue': { status: 409, body: { detail: 'done' } }, 'POST /families/f/sessions': { id: 's4' } })
    renderTab()
    await userEvent.click(screen.getByRole('button', { name: 'Start a session' }))
    expect(await screen.findByText('Nothing more to revisit in this session')).toBeInTheDocument()
  })

  it('shows the error when saving an attempt fails', async () => {
    mockFetch({
      'GET /families/f/baseline/next-cue': CUE,
      'POST /families/f/sessions': { id: 's1' },
      'POST /families/f/sessions/s1/attempts': ERR,
    })
    renderTab()
    await userEvent.click(screen.getByRole('button', { name: 'Start a session' }))
    await userEvent.click(await screen.findByRole('radio', { name: 'Remembered on their own' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save and continue' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Server unavailable')
  })
})

describe('UploadTab', () => {
  const photo = new File(['p'], 'photo.jpg', { type: 'image/jpeg' })
  // jsdom does not count files set by userEvent.upload toward `required`, so the click on the
  // submit button is blocked by validation there; submit the form directly instead.
  const submit = () => fireEvent.submit(document.querySelector('form'))

  it('requires a photo before it can submit', async () => {
    mockFetch({ 'GET /families/f/people': PEOPLE })
    render(<UploadTab familyId="f" onViewGraph={() => {}} />)
    expect(screen.getByRole('button', { name: 'Add to the family memories' })).toBeDisabled()
    expect(screen.getByText('Choose a photo first.')).toBeInTheDocument()
    await waitFor(() => expect(document.querySelectorAll('#family-people option')).toHaveLength(3))
  })

  it('explains the date format in the validation message', () => {
    mockFetch({ 'GET /families/f/people': PEOPLE })
    render(<UploadTab familyId="f" onViewGraph={() => {}} />)
    expect(screen.getByLabelText(/Roughly when/)).toHaveAttribute('title', expect.stringContaining('1985, 1985-06 or 1970s'))
  })

  it('still renders when the people list fails or is empty', async () => {
    mockFetch({ 'GET /families/f/people': ERR })
    const { unmount } = render(<UploadTab familyId="f" onViewGraph={() => {}} />)
    expect(screen.getByRole('heading', { name: 'Share a memory' })).toBeInTheDocument()
    unmount()
    mockFetch({ 'GET /families/f/people': [] })
    render(<UploadTab familyId="f" onViewGraph={() => {}} />)
    expect(screen.getByLabelText('Your name')).toBeInTheDocument()
  })

  it('sends the form, then polls processing until done', async () => {
    const onViewGraph = vi.fn()
    let polls = 0
    const fetch = mockFetch({
      'GET /families/f/people': PEOPLE,
      'POST /families/f/uploads': { media_item_id: 'm9', duplicate: false },
      'GET /families/f/media/m9/status': () => (++polls > 1 ? { status: 'done' } : { status: 'processing' }),
    })
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      render(<UploadTab familyId="f" onViewGraph={onViewGraph} />)
      await user.upload(screen.getByLabelText('Photo'), photo)
      expect(screen.getByAltText('Selected photo preview')).toHaveAttribute('src', 'blob:test/1')
      await user.type(screen.getByLabelText('Your name'), 'Cy Test')
      await user.type(screen.getByLabelText('What is this memory?'), 'A picnic.')
      await user.click(screen.getByRole('radio', { name: '4' }))
      expect(screen.getByRole('button', { name: 'Add to the family memories' })).toBeDisabled()
      await user.click(screen.getByRole('checkbox', { name: /Keep and use this memory/ }))
      expect(screen.getByRole('button', { name: 'Add to the family memories' })).toBeEnabled()
      submit()

      expect(await screen.findByRole('heading', { name: 'Thank you for sharing this memory' })).toBeInTheDocument()
      const body = fetch.mock.calls.find(([u]) => u.endsWith('/uploads'))[1].body
      expect(body.get('uploader_name')).toBe('Cy Test')
      expect(body.get('emotional_weight')).toBe('4')
      expect(body.get('photo')).toBe(photo)
      expect(body.has('caption')).toBe(false)
      expect(body.get('consent_store')).toBe('true')
      expect(body.get('consent_external_models')).toBe('false')

      await vi.advanceTimersByTimeAsync(1600)
      await user.click(await screen.findByRole('button', { name: 'See it in Memories' }))
      expect(onViewGraph).toHaveBeenCalled()
    } finally {
      vi.useRealTimers()
    }
  })

  it('shows an upload error, a duplicate note and a status check that could not reach the server', async () => {
    mockFetch({ 'GET /families/f/people': [], 'POST /families/f/uploads': ERR })
    const first = render(<UploadTab familyId="f" onViewGraph={() => {}} />)
    await userEvent.upload(screen.getByLabelText('Photo'), photo)
    await userEvent.type(screen.getByLabelText('Your name'), 'Cy')
    await userEvent.type(screen.getByLabelText('What is this memory?'), 'x')
    submit()
    expect(await screen.findByRole('alert')).toHaveTextContent('Server unavailable')
    first.unmount()

    mockFetch({
      'GET /families/f/people': [],
      'POST /families/f/uploads': { media_item_id: 'm1', duplicate: true },
      'GET /families/f/media/m1/status': ERR,
    })
    render(<UploadTab familyId="f" onViewGraph={() => {}} />)
    await userEvent.upload(screen.getByLabelText('Photo'), photo)
    await userEvent.type(screen.getByLabelText('Your name'), 'Cy')
    await userEvent.type(screen.getByLabelText('What is this memory?'), 'x')
    submit()
    expect(await screen.findByText(/already uploaded/)).toBeInTheDocument()
    expect(await screen.findByText(/taking longer than usual/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Check again' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Share another memory' }))
    expect(screen.getByRole('heading', { name: 'Share a memory' })).toBeInTheDocument()
  })

  it('stops polling after the time limit and lets the family check again', async () => {
    let state = 'processing'
    const fetch = mockFetch({
      'GET /families/f/people': [],
      'POST /families/f/uploads': { media_item_id: 'm3', duplicate: false },
      'GET /families/f/media/m3/status': () => ({ status: state }),
    })
    const polls = () => fetch.mock.calls.filter(([u]) => u.endsWith('/m3/status')).length
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      render(<UploadTab familyId="f" onViewGraph={() => {}} />)
      await user.upload(screen.getByLabelText('Photo'), photo)
      await user.type(screen.getByLabelText('Your name'), 'Cy')
      await user.type(screen.getByLabelText('What is this memory?'), 'x')
      await user.click(screen.getByRole('checkbox', { name: /Keep and use this memory/ }))
      submit()
      await screen.findByRole('heading', { name: 'Thank you for sharing this memory' })

      await vi.advanceTimersByTimeAsync(POLL_LIMIT_MS + 5000)
      expect(screen.getByText(/taking longer than usual/)).toBeInTheDocument()
      const stoppedAt = polls()
      await vi.advanceTimersByTimeAsync(60_000)
      expect(polls()).toBe(stoppedAt) // no more requests once stopped

      state = 'done'
      await user.click(screen.getByRole('button', { name: 'Check again' }))
      expect(await screen.findByRole('button', { name: 'See it in Memories' })).toBeInTheDocument()
      expect(polls()).toBe(stoppedAt + 1)
    } finally {
      vi.useRealTimers()
    }
  })

  it('explains a pending upload', async () => {
    mockFetch({
      'GET /families/f/people': [],
      'POST /families/f/uploads': { media_item_id: 'm2', duplicate: false },
      'GET /families/f/media/m2/status': { status: 'pending' },
    })
    render(<UploadTab familyId="f" onViewGraph={() => {}} />)
    await userEvent.upload(screen.getByLabelText('Photo'), photo)
    await userEvent.type(screen.getByLabelText('Your name'), 'Cy')
    await userEvent.type(screen.getByLabelText('What is this memory?'), 'x')
    submit()
    expect(await screen.findByText(/nothing is lost/)).toBeInTheDocument()
  })
})
