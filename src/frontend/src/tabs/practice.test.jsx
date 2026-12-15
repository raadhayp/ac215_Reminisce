// Progress, Schedule and Session views, with fetch mocked.
import { describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import ProgressTab from './ProgressTab.jsx'
import ScheduleTab from './ScheduleTab.jsx'
import SessionTab from './SessionTab.jsx'
import { ToastProvider } from '../components/Toast.jsx'
import { mockFetch } from '../test/mockFetch.js'
import { outcomeLabel, pct, plural, practisedAgo } from './practice.js'

const ERR = { status: 500, body: { detail: 'Server unavailable' } }
const withToasts = (ui) => render(<ToastProvider>{ui}</ToastProvider>)

const card = (n, over = {}) => ({
  session_id: `s${n}`,
  number: n,
  kind: 'adaptive',
  started_at: `2026-11-2${n}T10:00:00+00:00`,
  cues: 2,
  recall_score: 0.665,
  hint_cost: 1,
  mean_hint_level: 1,
  unaided_rate: 0.5,
  resonance_rated: 2,
  resonance_high: 0.5,
  resonance_medium: 0,
  resonance_low: 0.5,
  median_latency_ms: 3000,
  coverage_ok: true,
  coverage_share: 1,
  composite: 0.649,
  ...over,
})

const PROGRESS = {
  family_id: 'f',
  sessions: [card(1), card(2, { cues: 1, recall_score: 0.67, unaided_rate: 0, resonance_rated: 0 })],
  summary: {
    sessions: 2,
    cues: 3,
    unaided_rate: 0.3333,
    mean_hint_level: 1,
    recall_score: 0.6667,
    memories: 2,
    memories_practised: 1,
    memories_overdue: 1,
    trend: { unaided_rate: -0.5 },
  },
  memories: [
    { event_id: 'ev1', title: 'Beach day', attempts: 2, last_outcome: 'hinted', last_hint_level: 1, sessions_since_cued: 1, overdue: false },
    { event_id: 'ev2', title: 'Birthday party', attempts: 0, last_outcome: null, sessions_since_cued: null, overdue: true },
  ],
  message: null,
}

const HISTORY = {
  event_id: 'ev1',
  title: 'Beach day',
  attempts: [
    { session_id: 's1', session_number: 1, at: '2026-11-21T10:00:00+00:00', hint_level: 0, outcome: 'unaided', resonance: 'high', credit: 1 },
    { session_id: 's2', session_number: 2, at: '2026-11-22T10:00:00+00:00', hint_level: 1, outcome: 'hinted', resonance: null, credit: 0.67 },
  ],
  sessions_since_cued: 1,
  p: 0.72,
  model_version: 'm1',
  message: null,
}

describe('practice helpers', () => {
  it('formats and pluralises', () => {
    expect(pct(0.4167)).toBe('42%')
    expect(pct(null)).toBe('—')
    expect(plural(1, 'memory', 'memories')).toBe('1 memory')
    expect(plural(3, 'session')).toBe('3 sessions')
    expect(outcomeLabel('hinted', 2)).toBe('With hint 2')
    expect(outcomeLabel('incorrect', 0)).toBe('Not this time')
    expect(practisedAgo(null)).toBe('Not practised yet')
    expect(practisedAgo(1)).toBe('Practised in the latest session')
    expect(practisedAgo(2)).toBe('Practised 1 session ago')
    expect(practisedAgo(4)).toBe('Practised 3 sessions ago')
  })
})

describe('ProgressTab', () => {
  it('shows the summary, the chart with its table, memories and session cards', async () => {
    mockFetch({ 'GET /families/f/progress': PROGRESS, 'GET /families/f/memories/ev1/history': HISTORY })
    withToasts(<ProgressTab familyId="f" />)
    expect(await screen.findByText('Recall support score', { selector: '.stats dt' })).toBeInTheDocument()
    expect(screen.getByText('67%', { selector: '.stats__value' })).toBeInTheDocument()
    expect(screen.getByText('1 of 2')).toBeInTheDocument()

    const chart = screen.getByRole('img', { name: 'Recall support over practice sessions' })
    expect(chart).toHaveAccessibleDescription(/67% in session 1 and 67% in session 2/)
    expect(within(screen.getByRole('table')).getAllByRole('row')).toHaveLength(3) // header + 2

    // Newest session first; "memory" is singular for one cue.
    const cards = screen.getAllByRole('article')
    expect(within(cards[0]).getByRole('heading', { name: 'Session 2' })).toBeInTheDocument()
    expect(within(cards[0]).getByText('1 memory practised')).toBeInTheDocument()
    expect(within(cards[0]).getByText('not rated')).toBeInTheDocument()
    expect(within(cards[1]).getByText('2 memories practised')).toBeInTheDocument()

    expect(screen.getByText(/Last practised in session 2 of 2 · with hint 1/)).toBeInTheDocument()
    const party = screen.getByRole('button', { name: /Birthday party/ })
    expect(within(party).getByText('Due')).toBeInTheDocument()
    expect(within(party).getByText('Not practised yet')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: /Beach day/ }))
    const sheet = await screen.findByRole('dialog', { name: 'Beach day' })
    expect(await within(sheet).findByText('Practised in the latest session')).toBeInTheDocument()
    expect(within(sheet).getByText('72%')).toBeInTheDocument()
    expect(within(sheet).getByText('On their own')).toBeInTheDocument()
    expect(within(sheet).getByText('resonance not rated')).toBeInTheDocument()
  })

  it('draws the chart at the width of its card, so it fills a wide card', async () => {
    vi.stubGlobal(
      'ResizeObserver',
      class {
        constructor(cb) {
          this.cb = cb
        }
        observe() {
          this.cb([{ contentRect: { width: 900 } }])
        }
        disconnect() {}
      },
    )
    mockFetch({ 'GET /families/f/progress': PROGRESS })
    withToasts(<ProgressTab familyId="f" />)
    const chart = await screen.findByRole('img', { name: 'Recall support over practice sessions' })
    await waitFor(() => expect(chart).toHaveAttribute('viewBox', '0 0 900 140')) // 1:1, labels keep their size
  })

  it('says when there is no prediction', async () => {
    mockFetch({
      'GET /families/f/progress': PROGRESS,
      'GET /families/f/memories/ev1/history': { ...HISTORY, p: null, model_version: null },
    })
    withToasts(<ProgressTab familyId="f" />)
    await userEvent.click(await screen.findByRole('button', { name: /Beach day/ }))
    expect(await screen.findByText(/No prediction right now/)).toBeInTheDocument()
  })

  it('shows all sessions on request when there are many', async () => {
    const many = Array.from({ length: 8 }, (_, i) => card(i + 1, { session_id: `s${i + 1}` }))
    mockFetch({ 'GET /families/f/progress': { ...PROGRESS, sessions: many, summary: { ...PROGRESS.summary, sessions: 8 } } })
    withToasts(<ProgressTab familyId="f" />)
    expect(await screen.findAllByRole('article')).toHaveLength(4)
    await userEvent.click(screen.getByRole('button', { name: 'Show all 8 sessions' }))
    expect(screen.getAllByRole('article')).toHaveLength(8)
  })

  it('has a friendly empty state and an error state', async () => {
    mockFetch({ 'GET /families/f/progress': { ...PROGRESS, sessions: [] } })
    const first = withToasts(<ProgressTab familyId="f" />)
    expect(await screen.findByText('No practice sessions yet')).toBeInTheDocument()
    first.unmount()
    mockFetch({ 'GET /families/f/progress': ERR })
    withToasts(<ProgressTab familyId="f" />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Server unavailable')
  })

  it('never uses clinical wording', async () => {
    mockFetch({ 'GET /families/f/progress': PROGRESS })
    const { container } = withToasts(<ProgressTab familyId="f" />)
    await screen.findByText('Over time')
    expect(container.textContent).not.toMatch(/declin|impair|diagnos|dementia/i)
  })
})

const SUGGESTED = {
  suggested_date: '2026-12-03',
  last_session_at: '2026-12-01T10:00:00+00:00',
  min_gap_days: 2,
  due: [{ event_id: 'ev2', title: 'Birthday party', reason: 'not practised yet' }],
  model_available: true,
  next_scheduled: null,
  message: null,
}
const PLAN = { id: 'pl1', scheduled_for: '2026-12-04T15:00:00+00:00', kind: 'adaptive', status: 'scheduled', note: 'after lunch', session_id: null }

describe('ScheduleTab', () => {
  it('shows the suggestion with due memories and the planned sessions', async () => {
    mockFetch({
      'GET /families/f/schedule': [PLAN, { ...PLAN, id: 'pl0', status: 'cancelled', note: null }],
      'GET /families/f/schedule/suggested': SUGGESTED,
    })
    withToasts(<ScheduleTab familyId="f" />)
    expect(await screen.findByText('Suggested next session')).toBeInTheDocument()
    expect(screen.getByText('1 memory due')).toBeInTheDocument()
    expect(screen.getByText('not practised yet')).toBeInTheDocument()
    expect(await screen.findByText(/Adaptive session · after lunch/)).toBeInTheDocument()
    expect(screen.getByText('Done and cancelled (1)')).toBeInTheDocument()
    expect(screen.getByLabelText('Date and time')).toHaveValue('2026-12-03T10:00')
  })

  it('says the recall model is unavailable only when there are memories it would rank', async () => {
    const down = { ...SUGGESTED, model_available: false }
    mockFetch({ 'GET /families/f/schedule': [], 'GET /families/f/schedule/suggested': down })
    const first = withToasts(<ScheduleTab familyId="f" />)
    expect(await screen.findByText(/recall model is unavailable/)).toBeInTheDocument()
    first.unmount()
    // Down with nothing overdue: still an outage, not just "practised recently".
    const quiet = { ...down, due: [], message: 'Every memory was practised recently; any day from the suggested date is fine.' }
    mockFetch({ 'GET /families/f/schedule': [], 'GET /families/f/schedule/suggested': quiet })
    const second = withToasts(<ScheduleTab familyId="f" />)
    expect(await screen.findByText(/recall model is unavailable/)).toBeInTheDocument()
    second.unmount()
    mockFetch({
      'GET /families/f/schedule': [],
      'GET /families/f/schedule/suggested': { ...down, model_available: null, due: [], message: 'Add memories with family-confirmed details before planning practice.' },
    })
    withToasts(<ScheduleTab familyId="f" />)
    expect(await screen.findByText(/Add memories with family-confirmed details/)).toBeInTheDocument()
    expect(screen.queryByText(/recall model is unavailable/)).not.toBeInTheDocument()
  })

  it('adds a plan, marks one done and cancels one', async () => {
    const fetch = mockFetch({
      'GET /families/f/schedule': [PLAN],
      'GET /families/f/schedule/suggested': SUGGESTED,
      'POST /families/f/schedule': { ...PLAN, id: 'pl2' },
      'PATCH /families/f/schedule/pl1': (_, o) => ({ ...PLAN, ...JSON.parse(o.body) }),
    })
    withToasts(<ScheduleTab familyId="f" />)
    await userEvent.type(await screen.findByLabelText(/Note/), 'with the album')
    await userEvent.click(screen.getByRole('radio', { name: 'Baseline' }))
    await userEvent.click(screen.getByRole('button', { name: 'Add to the schedule' }))
    expect(await screen.findByText('Session planned')).toBeInTheDocument()
    const post = fetch.mock.calls.find(([u, o]) => o?.method === 'POST' && u.endsWith('/schedule'))
    const body = JSON.parse(post[1].body)
    expect(body).toMatchObject({ kind: 'baseline', note: 'with the album' })
    expect(new Date(body.scheduled_for).toISOString()).toBe(body.scheduled_for)

    await userEvent.click(screen.getByRole('button', { name: /^Mark done/ }))
    expect(await screen.findByText('Marked done')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /^Cancel/ }))
    const patches = fetch.mock.calls.filter(([, o]) => o?.method === 'PATCH').map(([, o]) => JSON.parse(o.body))
    await waitFor(() => expect(patches).toEqual([{ status: 'done' }, { status: 'cancelled' }]))
  })

  it('Start now creates a session, links the plan and hands the session over', async () => {
    const started = []
    const fetch = mockFetch({
      'GET /families/f/schedule': [PLAN],
      'GET /families/f/schedule/suggested': SUGGESTED,
      'POST /families/f/sessions': { id: 'sess1', kind: 'adaptive' },
      'PATCH /families/f/schedule/pl1': { ...PLAN, status: 'done', session_id: 'sess1' },
    })
    withToasts(<ScheduleTab familyId="f" onStartSession={(s) => started.push(s)} />)
    await userEvent.click(await screen.findByRole('button', { name: /^Start now: / }))
    await waitFor(() => expect(started).toEqual([{ id: 'sess1', kind: 'adaptive' }]))
    const patch = fetch.mock.calls.find(([, o]) => o?.method === 'PATCH')
    expect(JSON.parse(patch[1].body)).toEqual({ session_id: 'sess1', status: 'done' })
  })

  it('Start now from the suggestion plans a session for now when nothing is planned today', async () => {
    const started = []
    const fetch = mockFetch({
      'GET /families/f/schedule': [],
      'GET /families/f/schedule/suggested': { ...SUGGESTED, due: [], message: 'Every memory was practised recently.' },
      'POST /families/f/schedule': { ...PLAN, id: 'now1' },
      'POST /families/f/sessions': { id: 'sess2', kind: 'adaptive' },
      'PATCH /families/f/schedule/now1': {},
    })
    withToasts(<ScheduleTab familyId="f" onStartSession={(s) => started.push(s)} />)
    expect(await screen.findByText('Nothing planned')).toBeInTheDocument()
    expect(screen.getByText('Every memory was practised recently.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Start now' }))
    await waitFor(() => expect(started).toHaveLength(1))
    expect(fetch.mock.calls.some(([u, o]) => u.endsWith('/schedule/now1') && o.method === 'PATCH')).toBe(true)
  })

  it('shows an error when starting fails, and still offers the form without a suggestion', async () => {
    mockFetch({
      'GET /families/f/schedule': [PLAN],
      'GET /families/f/schedule/suggested': ERR,
      'POST /families/f/sessions': ERR,
    })
    withToasts(<ScheduleTab familyId="f" />)
    expect(await screen.findByLabelText('Date and time')).toBeInTheDocument()
    await userEvent.click(await screen.findByRole('button', { name: /^Start now: / }))
    expect((await screen.findAllByRole('alert')).at(-1)).toHaveTextContent('Server unavailable')
  })
})

const CUE = {
  event_id: 'ev1',
  title: 'Picnic',
  photo_url: null,
  position: 1,
  total: 2,
  start_hint_level: 0,
  hints: [0, 1, 2, 3].map((level) => ({ level, text: `hint text ${level}` })),
}

describe('SessionTab fixes', () => {
  it('does not fetch a cue before a session starts', async () => {
    const fetch = mockFetch({ 'GET /families/f/baseline/next-cue': CUE, 'POST /families/f/sessions': { id: 's1' } })
    withToasts(<SessionTab familyId="f" />)
    await new Promise((r) => setTimeout(r, 20))
    expect(fetch).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Start a session' }))
    await screen.findByText('Memory 1 of 2')
    expect(fetch.mock.calls.filter(([u]) => u.includes('next-cue'))).toHaveLength(1)
  })

  it('offers only outcomes that agree with the hints shown, and sends the start level', async () => {
    const fetch = mockFetch({
      'GET /families/f/adaptive/next-cue': { ...CUE, mode: 'adaptive', p: 0.4, model_version: 'm', start_hint_level: 2 },
      'POST /families/f/sessions': { id: 's1', kind: 'adaptive' },
      'POST /families/f/sessions/s1/attempts': {},
    })
    withToasts(<SessionTab familyId="f" />)
    await userEvent.click(screen.getByRole('radio', { name: /Adaptive/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Start a session' }))
    await screen.findByText('Memory 1 of 2')
    expect(screen.queryByRole('radio', { name: 'Remembered on their own' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('radio', { name: 'Remembered with a hint' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save and continue' }))
    const attempt = fetch.mock.calls.find(([u]) => u.endsWith('/attempts'))
    expect(JSON.parse(attempt[1].body)).toMatchObject({ start_hint_level: 2, hint_level: 2, outcome: 'hinted' })
  })

  it('clears "on their own" when a hint is shown after choosing it', async () => {
    mockFetch({ 'GET /families/f/baseline/next-cue': CUE, 'POST /families/f/sessions': { id: 's1' } })
    withToasts(<SessionTab familyId="f" />)
    await userEvent.click(screen.getByRole('button', { name: 'Start a session' }))
    await userEvent.click(await screen.findByRole('radio', { name: 'Remembered on their own' }))
    expect(screen.queryByRole('radio', { name: 'Remembered with a hint' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Show the next hint' }))
    expect(screen.queryByRole('radio', { name: 'Remembered on their own' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save and continue' })).toBeDisabled()
  })

  it('ends the running session when the view is left', async () => {
    const fetch = mockFetch({
      'GET /families/f/baseline/next-cue': CUE,
      'POST /families/f/sessions': { id: 's9' },
      'POST /families/f/sessions/s9/end': {},
    })
    const view = withToasts(<SessionTab familyId="f" />)
    await userEvent.click(screen.getByRole('button', { name: 'Start a session' }))
    await screen.findByText('Memory 1 of 2')
    view.unmount()
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => u.endsWith('/sessions/s9/end'))).toBe(true))
    const end = fetch.mock.calls.find(([u]) => u.endsWith('/end'))
    expect(end[1].keepalive).toBe(true)
    expect(JSON.parse(end[1].body)).toEqual({ stop_reason: 'left the session view' })
  })

  it('does not end anything when no session was started', async () => {
    const fetch = mockFetch({})
    const view = withToasts(<SessionTab familyId="f" />)
    view.unmount()
    await new Promise((r) => setTimeout(r, 20))
    expect(fetch).not.toHaveBeenCalled()
  })

  it('takes over a session started from Schedule', async () => {
    let taken = 0
    mockFetch({ 'GET /families/f/adaptive/next-cue': { ...CUE, mode: 'adaptive', p: 0.5, model_version: 'm' } })
    withToasts(<SessionTab familyId="f" initialSession={{ id: 'h1', kind: 'adaptive' }} onSessionTaken={() => taken++} />)
    expect(await screen.findByText('Memory 1 of 2')).toBeInTheDocument()
    expect(screen.getByText('0 memories recorded this session')).toBeInTheDocument()
    expect(taken).toBeGreaterThan(0)
  })
})
