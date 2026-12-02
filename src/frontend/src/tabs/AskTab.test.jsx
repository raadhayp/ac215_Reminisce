import { describe, expect, it } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import AskTab from './AskTab.jsx'
import SUGGESTIONS from './askSuggestions.json'
import { MEMORY, mockFetch } from '../test/mockFetch.js'

const GROUNDED = {
  conversation_id: 'c1',
  answer: 'You had a picnic by the lake in 1958.',
  citations: [{ event_id: 'ev1', title: 'Picnic by the lake', score: 0.71 }],
  grounded: true,
  model: 'gpt-test',
  source: 'cached',
}
const NOT_FOUND = {
  conversation_id: 'c1',
  answer: "I don't have a memory about that yet.",
  citations: [],
  grounded: false,
  model: 'none',
  source: 'not_found',
}

const question = () => screen.getByRole('textbox', { name: 'Your question' })
const body = (fetch, i) => JSON.parse(fetch.mock.calls[i][1].body)

describe('AskTab', () => {
  it('starts empty with the family suggestions', () => {
    render(<AskTab familyId="fam-marsh" />)
    expect(screen.getByRole('heading', { name: 'Ask' })).toBeInTheDocument()
    expect(screen.getByText('Ask about a memory')).toBeInTheDocument()
    const [first, second, third, fourth] = SUGGESTIONS['fam-marsh']
    for (const q of [first, second, third]) expect(screen.getByRole('button', { name: q })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: fourth })).not.toBeInTheDocument()
  })

  it('shows a template answer as a list of memories', async () => {
    const answer = "Here are the memories that best match your question:\n- Picnic: 1958, Lake Town.\n- Fair: 1960."
    mockFetch({ 'POST /families/f/chat': { ...GROUNDED, answer, source: 'template', model: 'template' } })
    render(<AskTab familyId="f" />)
    await userEvent.type(question(), 'Picnic?{Enter}')
    const card = await screen.findByRole('article', { name: 'Answer' })
    expect(within(card).getByText('Here are the memories that best match your question:')).toBeInTheDocument()
    expect(within(card).getAllByRole('listitem').map((li) => li.textContent)).toEqual(
      expect.arrayContaining(['Picnic: 1958, Lake Town.', 'Fair: 1960.']),
    )
  })

  it('sends with Enter, shows loading, then the answer with a grounded badge', async () => {
    let resolve
    const fetch = mockFetch({ 'POST /families/f/chat': () => new Promise((r) => (resolve = r)) })
    render(<AskTab familyId="f" />)
    await userEvent.type(question(), 'Where was the picnic?{Enter}')

    expect(screen.getByText('Where was the picnic?')).toBeInTheDocument()
    expect(screen.getByText('Looking through the memories…')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Asking…' })).toBeDisabled()
    expect(question()).toHaveValue('')
    expect(body(fetch, 0)).toEqual({ message: 'Where was the picnic?', conversation_id: null })

    resolve(GROUNDED) // mockFetch wraps the route value in a 200 reply
    const answer = await screen.findByRole('article', { name: 'Answer' })
    expect(answer).toHaveTextContent('You had a picnic by the lake in 1958.')
    expect(within(answer).getByText("From your family's memories")).toBeInTheDocument()
    expect(answer).toHaveTextContent('A recorded answer from gpt-test, replayed.')
    expect(screen.getByText('Answer ready, from 1 memory.')).toBeInTheDocument()
  })

  it('Shift+Enter adds a new line and the counter follows the text', async () => {
    const fetch = mockFetch({})
    render(<AskTab familyId="f" />)
    await userEvent.type(question(), 'one{Shift>}{Enter}{/Shift}two')
    expect(question()).toHaveValue('one\ntwo')
    expect(screen.getByText(/7 \/ 500/)).toBeInTheDocument()
    expect(question()).toHaveAttribute('maxLength', '500')
    expect(fetch).not.toHaveBeenCalled()
  })

  it('keeps one conversation and opens a cited memory in a sheet', async () => {
    const fetch = mockFetch({ 'POST /families/f/chat': GROUNDED, 'GET /families/f/memories/ev1': MEMORY })
    render(<AskTab familyId="f" />)
    await userEvent.type(question(), 'First?{Enter}')
    await screen.findByRole('article', { name: 'Answer' })
    await userEvent.type(question(), 'Second?{Enter}')
    await waitFor(() => expect(screen.getAllByRole('article', { name: 'Answer' })).toHaveLength(2))
    expect(body(fetch, 1).conversation_id).toBe('c1')

    await userEvent.click(screen.getAllByRole('button', { name: 'Picnic by the lake' })[0])
    const sheet = await screen.findByRole('dialog', { name: 'Picnic by the lake' })
    expect(await within(sheet).findByText('a red blanket')).toBeInTheDocument() // unverified, labelled
    expect(within(sheet).getByText('Lake Town', { selector: '.facts__value' })).toBeInTheDocument()
    await userEvent.click(within(sheet).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('shows the not-found badge and no citations', async () => {
    mockFetch({ 'POST /families/f/chat': NOT_FOUND })
    render(<AskTab familyId="f" />)
    await userEvent.type(question(), 'What is the capital of France?{Enter}')
    const answer = await screen.findByRole('article', { name: 'Answer' })
    expect(within(answer).getByText('No memory found')).toBeInTheDocument()
    expect(within(answer).queryByText('Memories used')).not.toBeInTheDocument()
    expect(answer).toHaveTextContent('so no AI model was asked')
  })

  it('a suggested question is sent as is and then leaves the list', async () => {
    const fetch = mockFetch({ 'POST /families/fam-marsh/chat': { ...GROUNDED, source: 'template', model: 'template' } })
    render(<AskTab familyId="fam-marsh" />)
    const q = SUGGESTIONS['fam-marsh'][0]
    await userEvent.click(screen.getByRole('button', { name: q }))
    const answer = await screen.findByRole('article', { name: 'Answer' })
    expect(answer).toHaveTextContent('without an AI model')
    expect(body(fetch, 0).message).toBe(q)
    expect(screen.queryByRole('button', { name: q })).not.toBeInTheDocument()
  })

  it('shows an error and retries the same question', async () => {
    let calls = 0
    mockFetch({
      'POST /families/f/chat': () => (++calls === 1 ? { status: 500, body: { detail: 'Server unavailable' } } : GROUNDED),
    })
    render(<AskTab familyId="f" />)
    await userEvent.type(question(), 'Where?{Enter}')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Server unavailable')
    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('article', { name: 'Answer' })).toBeInTheDocument()
    expect(screen.getAllByText('Where?')).toHaveLength(1)
  })

  it('keeps a separate conversation per family', async () => {
    mockFetch({ 'POST /families/f/chat': GROUNDED })
    const { rerender } = render(<AskTab familyId="f" />)
    await userEvent.type(question(), 'Where?{Enter}')
    await screen.findByRole('article', { name: 'Answer' })
    rerender(<AskTab familyId="g" />)
    expect(screen.getByText('Ask about a memory')).toBeInTheDocument()
    rerender(<AskTab familyId="f" />)
    expect(screen.getByRole('article', { name: 'Answer' })).toBeInTheDocument()
  })
})
