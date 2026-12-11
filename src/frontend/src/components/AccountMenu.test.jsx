import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App.jsx'
import { FAMILIES, RUN, mockFetch } from '../test/mockFetch.js'

const ANN = { id: 'u1', email: 'ann@example.com', display_name: 'Ann', families: [] }
const OURS = { id: 'fam-ours-1a2b3c', name: 'Our Family', focal_person: 'Rosa', memories: 0, mine: true }

/**
 * A tiny fake backend with state: who is signed in and which families exist, so the app's
 * reloads after sign in / new family / sign out see the change.
 */
function fakeBackend({ signedIn = false, ownsOurs = false } = {}) {
  const state = { account: signedIn ? { ...ANN } : null, families: [...FAMILIES] }
  if (ownsOurs) {
    state.families.unshift(OURS)
    state.account.families = [{ id: OURS.id, name: OURS.name, role: 'owner' }]
  }
  const body = (options) => JSON.parse(options.body)
  const fetch = mockFetch({
    'GET /auth/me': () => state.account || { status: 401, body: { detail: 'not logged in' } },
    'GET /families': () => state.families,
    'GET /runs/latest': RUN,
    'GET /families/fam-a/memories': [],
    'GET /families/fam-a/people': [],
    [`GET /families/${OURS.id}/memories`]: [],
    [`GET /families/${OURS.id}/people`]: [],
    'POST /auth/login': (url, options) => {
      if (body(options).password !== 'right-password') {
        return { status: 401, body: { detail: 'wrong e-mail or password' } }
      }
      state.account = { ...ANN }
      return state.account
    },
    'POST /auth/signup': (url, options) => {
      state.account = { ...ANN, display_name: body(options).display_name }
      return state.account
    },
    'POST /auth/logout': () => {
      state.account = null
      return null
    },
    'POST /families': (url, options) => {
      const { name } = body(options)
      state.families.unshift({ ...OURS, name })
      state.account.families = [{ id: OURS.id, name, role: 'owner' }]
      return { id: OURS.id, name, role: 'owner' }
    },
    [`POST /families/${OURS.id}/members`]: (url, options) => ({
      family_id: OURS.id,
      email: body(options).email,
      role: 'member',
    }),
  })
  return { state, fetch }
}

const sheet = () => screen.getByRole('dialog')
const accountButton = (name) => screen.findByRole('button', { name })

describe('AccountMenu', () => {
  it('signs in from the header and shows the account name', async () => {
    const { fetch } = fakeBackend()
    render(<App />)
    await userEvent.click(await accountButton('Sign in'))
    await userEvent.type(within(sheet()).getByLabelText('E-mail'), 'ann@example.com')
    await userEvent.type(within(sheet()).getByLabelText('Password'), 'right-password')
    await userEvent.click(within(sheet()).getByRole('button', { name: 'Sign in' }))
    expect(await accountButton('Ann')).toBeInTheDocument()
    const login = fetch.mock.calls.find(([url]) => url === '/api/auth/login')
    expect(JSON.parse(login[1].body)).toEqual({ email: 'ann@example.com', password: 'right-password' })
  })

  it('shows a wrong password inline and stays signed out', async () => {
    fakeBackend()
    render(<App />)
    await userEvent.click(await accountButton('Sign in'))
    await userEvent.type(within(sheet()).getByLabelText('E-mail'), 'ann@example.com')
    await userEvent.type(within(sheet()).getByLabelText('Password'), 'wrong-password')
    await userEvent.click(within(sheet()).getByRole('button', { name: 'Sign in' }))
    expect(await within(sheet()).findByRole('alert')).toHaveTextContent('wrong e-mail or password')
    expect(sheet()).toBeInTheDocument()
  })

  it('creates an account with a name', async () => {
    fakeBackend()
    render(<App />)
    await userEvent.click(await accountButton('Sign in'))
    await userEvent.click(within(sheet()).getByRole('radio', { name: 'Create account' }))
    await userEvent.type(within(sheet()).getByLabelText('Your name'), 'Annie')
    await userEvent.type(within(sheet()).getByLabelText('E-mail'), 'ann@example.com')
    await userEvent.type(within(sheet()).getByLabelText(/Password/), 'right-password')
    await userEvent.click(within(sheet()).getByRole('button', { name: 'Create account' }))
    expect(await accountButton('Annie')).toBeInTheDocument()
  })

  it('creates a private family and switches to it', async () => {
    const { fetch } = fakeBackend({ signedIn: true })
    render(<App />)
    await userEvent.click(await accountButton('Ann'))
    await userEvent.type(within(sheet()).getByLabelText('Family name'), 'Our Family')
    await userEvent.type(within(sheet()).getByLabelText('Whose memories?'), 'Rosa')
    await userEvent.click(within(sheet()).getByRole('button', { name: 'Create family' }))
    expect(await screen.findByText(/Only you can see it/)).toBeInTheDocument()
    const select = screen.getByRole('combobox', { name: 'Family' })
    await screen.findByRole('option', { name: 'Our Family' })
    expect(select).toHaveValue(OURS.id)
    expect(within(select).getByRole('group', { name: 'Your families' })).toBeInTheDocument()
    expect(within(select).getByRole('group', { name: 'Sample families' })).toBeInTheDocument()
    const create = fetch.mock.calls.find(([url, o]) => url === '/api/families' && o?.method === 'POST')
    expect(JSON.parse(create[1].body)).toEqual({ name: 'Our Family', focal_person: 'Rosa' })
  })

  it('lets the owner add a member to the family on screen', async () => {
    localStorage.setItem('reminisce.family', OURS.id)
    fakeBackend({ signedIn: true, ownsOurs: true })
    render(<App />)
    await userEvent.click(await accountButton('Ann'))
    await userEvent.type(within(sheet()).getByLabelText('Their e-mail'), 'bob@example.com')
    await userEvent.click(within(sheet()).getByRole('button', { name: 'Add member' }))
    expect(
      await screen.findByText('If bob@example.com has an account, they can now see Our Family.'),
    ).toBeInTheDocument()
  })

  it('offers no member form for a sample family', async () => {
    localStorage.setItem('reminisce.family', 'fam-a')
    fakeBackend({ signedIn: true, ownsOurs: true })
    render(<App />)
    await userEvent.click(await accountButton('Ann'))
    expect(within(sheet()).queryByLabelText('Their e-mail')).not.toBeInTheDocument()
    expect(within(sheet()).getByText('Our Family')).toBeInTheDocument() // listed under Your families
  })

  it('signs out, drops the private family and goes back to the sign-in button', async () => {
    localStorage.setItem('reminisce.family', OURS.id)
    const { state } = fakeBackend({ signedIn: true, ownsOurs: true })
    render(<App />)
    await userEvent.click(await accountButton('Ann'))
    state.families = state.families.filter((f) => !f.mine) // what the API lists when signed out
    await userEvent.click(within(sheet()).getByRole('button', { name: 'Sign out' }))
    expect(await accountButton('Sign in')).toBeInTheDocument()
    await screen.findByRole('option', { name: 'The Test family' })
    expect(screen.queryByRole('option', { name: 'Our Family' })).not.toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Family' })).toHaveValue('fam-a')
  })
})
