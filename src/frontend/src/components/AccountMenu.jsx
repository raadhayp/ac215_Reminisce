import { useState } from 'react'
import { api } from '../api.js'
import { Button } from './Button.jsx'
import { Field } from './Field.jsx'
import { SegmentedControl } from './SegmentedControl.jsx'
import { Sheet } from './Sheet.jsx'
import { useToast } from './toastContext.js'

/**
 * Header account control. Signed out: "Sign in" opens a sheet to sign in or create an account.
 * Signed in: the account's name opens a sheet to create a private family, add a member to the
 * family on screen (owners only) and sign out. The sample families stay readable either way.
 *
 * `me` is the useApi result of api.me() (null data means signed out); `onChange(familyId?)` asks the
 * app to reload the account and the family list, and optionally to switch to a family.
 */
export function AccountMenu({ me, activeFamily, onChange }) {
  const [open, setOpen] = useState(false)
  if (me.loading && !me.data) return null
  const account = me.data
  return (
    <div className="account">
      <Button variant="quiet" icon="user" onClick={() => setOpen(true)}>
        <span className="account__label">{account ? account.display_name : 'Sign in'}</span>
      </Button>
      {open && (
        <Sheet title={account ? 'Your account' : 'Sign in'} onClose={() => setOpen(false)}>
          {account ? (
            <AccountPanel
              account={account}
              activeFamily={activeFamily}
              onChange={onChange}
              onDone={() => setOpen(false)}
            />
          ) : (
            <SignInForm
              onSignedIn={() => {
                setOpen(false)
                onChange()
              }}
            />
          )}
        </Sheet>
      )}
    </div>
  )
}

/** Runs an async action with a busy flag and an inline error message. */
function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function run(action) {
    setBusy(true)
    setError('')
    try {
      return await action()
    } catch (err) {
      setError(err.message)
      return null
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, run }
}

function FormError({ message }) {
  return message ? (
    <p className="form-error" role="alert">
      {message}
    </p>
  ) : null
}

function SignInForm({ onSignedIn }) {
  const [mode, setMode] = useState('signin')
  const [form, setForm] = useState({ email: '', password: '', display_name: '' })
  const { busy, error, run } = useAction()
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })

  async function onSubmit(e) {
    e.preventDefault()
    const ok = await run(() =>
      mode === 'signin' ? api.login(form.email, form.password) : api.signup(form),
    )
    if (ok) onSignedIn()
  }

  return (
    <form className="stack" onSubmit={onSubmit}>
      <p>
        The sample families are open to everyone. Sign in to keep your own family's memories
        private to the people you invite.
      </p>
      <SegmentedControl
        legend="Account"
        hideLegend
        name="account-mode"
        options={[
          { value: 'signin', label: 'Sign in' },
          { value: 'signup', label: 'Create account' },
        ]}
        value={mode}
        onChange={setMode}
      />
      {mode === 'signup' && (
        <Field label="Your name">
          <input required autoComplete="name" maxLength={100} value={form.display_name} onChange={set('display_name')} />
        </Field>
      )}
      <Field label="E-mail">
        <input required type="email" autoComplete="email" value={form.email} onChange={set('email')} />
      </Field>
      <Field label="Password" hint={mode === 'signup' ? 'At least 8 characters.' : undefined}>
        <input
          required
          type="password"
          minLength={8}
          autoComplete={mode === 'signin' ? 'current-password' : 'new-password'}
          value={form.password}
          onChange={set('password')}
        />
      </Field>
      <FormError message={error} />
      <Button type="submit" variant="primary" busy={busy} busyLabel="One moment…">
        {mode === 'signin' ? 'Sign in' : 'Create account'}
      </Button>
    </form>
  )
}

function AccountPanel({ account, activeFamily, onChange, onDone }) {
  const toast = useToast()
  const family = useAction()
  const member = useAction()
  const signout = useAction()
  const [newFamily, setNewFamily] = useState({ name: '', focal_person: '' })
  const [email, setEmail] = useState('')
  const owned = account.families.find((f) => f.id === activeFamily && f.role === 'owner')

  async function createFamily(e) {
    e.preventDefault()
    const created = await family.run(() => api.createFamily(newFamily))
    if (created) {
      toast(`Created ${created.name}. Only you can see it until you add members.`)
      onChange(created.id)
      onDone()
    }
  }

  async function addMember(e) {
    e.preventDefault()
    const added = await member.run(() => api.addMember(activeFamily, email))
    if (added) {
      toast(`If ${added.email} has an account, they can now see ${owned.name}.`)
      setEmail('')
    }
  }

  async function signOut() {
    await signout.run(() => api.logout())
    onChange('') // back to the first family the app can show; private ones are gone
    onDone()
  }

  return (
    <div className="stack">
      <p>
        Signed in as <strong>{account.display_name}</strong> ({account.email}).
      </p>
      {account.families.length > 0 && (
        <div>
          <h3 className="field__label">Your families</h3>
          <ul className="account__families">
            {account.families.map((f) => (
              <li key={f.id}>
                {f.name} <span className="field__optional">({f.role})</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <form className="stack" onSubmit={createFamily}>
        <h3 className="field__label">New private family</h3>
        <Field label="Family name" hint="For example: The Russo family">
          <input required maxLength={100} value={newFamily.name} onChange={(e) => setNewFamily({ ...newFamily, name: e.target.value })} />
        </Field>
        <Field label="Whose memories?" hint="The person the family will remember with.">
          <input
            required
            maxLength={100}
            value={newFamily.focal_person}
            onChange={(e) => setNewFamily({ ...newFamily, focal_person: e.target.value })}
          />
        </Field>
        <FormError message={family.error} />
        <Button type="submit" busy={family.busy} busyLabel="Creating…">
          Create family
        </Button>
      </form>

      {owned && (
        <form className="stack" onSubmit={addMember}>
          <h3 className="field__label">Add someone to {owned.name}</h3>
          <Field label="Their e-mail" hint="They need an account first.">
            <input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <FormError message={member.error} />
          <Button type="submit" busy={member.busy} busyLabel="Adding…">
            Add member
          </Button>
        </form>
      )}

      <FormError message={signout.error} />
      <Button variant="quiet" onClick={signOut} busy={signout.busy} busyLabel="Signing out…">
        Sign out
      </Button>
    </div>
  )
}
