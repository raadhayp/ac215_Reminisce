import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { Async, Empty, ErrorState } from '../components/States.jsx'
import { Badge } from '../components/Badge.jsx'
import { Button } from '../components/Button.jsx'
import { Card } from '../components/Card.jsx'
import { Field } from '../components/Field.jsx'
import { PageHeader } from '../components/PageHeader.jsx'
import { SegmentedControl } from '../components/SegmentedControl.jsx'
import { useToast } from '../components/toastContext.js'
import { dateTime, dayLabel, plural } from './practice.js'
import './practice.css'

const KINDS = [
  { value: 'adaptive', label: 'Adaptive' },
  { value: 'baseline', label: 'Baseline' },
]
const STATUS = { scheduled: 'Planned', done: 'Done', cancelled: 'Cancelled' }

/** The value a datetime-local input wants ("2026-12-03T10:00") for a date at 10:00 local time. */
const atTen = (isoDate) => `${isoDate}T10:00`

/** Today's local date as "YYYY-MM-DD". */
const localToday = () => new Date().toLocaleDateString('en-CA')

function Suggested({ suggestion, onStart, starting }) {
  const s = suggestion
  // "Start now" takes over today's plan; a plan for another day is left as it is.
  const plannedToday =
    s.next_scheduled && new Date(s.next_scheduled.scheduled_for).toDateString() === new Date().toDateString()
  return (
    <Card className="suggest" aria-labelledby="suggest-title">
      <h3 id="suggest-title">Suggested next session</h3>
      <p className="suggest__date">{dayLabel(s.suggested_date)}</p>
      <p className="muted">
        {s.last_session_at
          ? `At least ${s.min_gap_days} days after the last practice session, so memories have time to settle.`
          : 'No practice sessions yet, so any day works.'}
        {/* null: no memories to predict for, which is not an unavailable model. */}
        {s.model_available === false && ' The recall model is unavailable, so only the every-few-sessions rule is used.'}
      </p>
      {s.next_scheduled && (
        <p className="suggest__planned">
          <Badge tone="accent" icon="schedule">
            Already planned
          </Badge>{' '}
          {dateTime(s.next_scheduled.scheduled_for)}
        </p>
      )}
      {s.due.length > 0 ? (
        <>
          <h4 className="suggest__due-title">{plural(s.due.length, 'memory', 'memories')} due</h4>
          <ul className="suggest__due">
            {s.due.map((m) => (
              <li key={m.event_id}>
                <span className="suggest__due-name">{m.title}</span>
                <span className="suggest__due-why">{m.reason}</span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p>{s.message}</p>
      )}
      <Button variant="primary" icon="session" onClick={() => onStart(plannedToday ? s.next_scheduled : null)} busy={starting} busyLabel="Starting…">
        Start now
      </Button>
    </Card>
  )
}

function PlanRow({ plan, onStart, onChange, busy }) {
  return (
    <li className="plan">
      <div className="plan__text">
        <span className="plan__when">{dateTime(plan.scheduled_for)}</span>
        <span className="plan__meta">
          {KINDS.find((k) => k.value === plan.kind)?.label} session{plan.note ? ` · ${plan.note}` : ''}
        </span>
      </div>
      {plan.status === 'scheduled' ? (
        <div className="plan__actions">
          <Button variant="primary" onClick={() => onStart(plan)} disabled={busy} aria-label={`Start now: ${dateTime(plan.scheduled_for)}`}>
            Start now
          </Button>
          <Button onClick={() => onChange(plan, { status: 'done' })} disabled={busy} aria-label={`Mark done: ${dateTime(plan.scheduled_for)}`}>
            Mark done
          </Button>
          <Button variant="quiet" onClick={() => onChange(plan, { status: 'cancelled' })} disabled={busy} aria-label={`Cancel: ${dateTime(plan.scheduled_for)}`}>
            Cancel
          </Button>
        </div>
      ) : (
        <Badge tone={plan.status === 'done' ? 'verified' : 'neutral'} icon={plan.status === 'done' ? 'check' : 'close'}>
          {STATUS[plan.status]}
        </Badge>
      )}
    </li>
  )
}

function AddForm({ familyId, defaultDate, onAdded }) {
  const [when, setWhen] = useState(atTen(defaultDate))
  const [kind, setKind] = useState('adaptive')
  const [note, setNote] = useState('')
  const [state, setState] = useState({ status: 'idle' })
  const toast = useToast()

  async function submit(e) {
    e.preventDefault()
    setState({ status: 'saving' })
    try {
      await api.addSchedule(familyId, { scheduled_for: new Date(when).toISOString(), kind, note: note.trim() || null })
      setNote('')
      setState({ status: 'idle' })
      toast('Session planned')
      onAdded()
    } catch (error) {
      setState({ status: 'error', error })
    }
  }

  return (
    <Card as="form" className="plan-form" onSubmit={submit} aria-labelledby="plan-form-title">
      <h3 id="plan-form-title">Plan a session</h3>
      <Field label="Date and time">
        <input type="datetime-local" required value={when} onChange={(e) => setWhen(e.target.value)} />
      </Field>
      <SegmentedControl legend="Session type" name="plan-kind" options={KINDS} value={kind} onChange={setKind} />
      <Field label="Note" optional hint="For example, after lunch, with the photo album.">
        <input type="text" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      {state.status === 'error' && <ErrorState error={state.error} />}
      <Button type="submit" variant="secondary" icon="schedule" busy={state.status === 'saving'} busyLabel="Saving…" disabled={!when}>
        Add to the schedule
      </Button>
    </Card>
  )
}

export default function ScheduleTab({ familyId, onStartSession = () => {} }) {
  const loadPlans = useCallback(() => api.schedule(familyId), [familyId])
  const loadSuggestion = useCallback(() => api.suggestedSession(familyId), [familyId])
  const plans = useApi(loadPlans)
  const suggestion = useApi(loadSuggestion)
  const [action, setAction] = useState({ status: 'idle' })
  const toast = useToast()
  // False once App unmounts this tab (it remounts on every family or tab change).
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  const reload = () => {
    plans.reload()
    suggestion.reload()
  }

  async function change(plan, update) {
    setAction({ status: 'busy' })
    try {
      await api.updateSchedule(familyId, plan.id, update)
      setAction({ status: 'idle' })
      toast(update.status === 'cancelled' ? 'Cancelled' : 'Marked done')
      reload()
    } catch (error) {
      setAction({ status: 'error', error })
    }
  }

  /** Start a session for this plan (or a new plan for now), link it, and open the Session view. */
  async function start(plan) {
    setAction({ status: 'starting' })
    try {
      const target = plan || (await api.addSchedule(familyId, { scheduled_for: new Date().toISOString(), kind: 'adaptive' }))
      const session = await api.startSession(familyId, target.kind)
      await api.updateSchedule(familyId, target.id, { session_id: session.id, status: 'done' })
      if (alive.current) onStartSession(session)
    } catch (error) {
      if (!alive.current) return
      setAction({ status: 'error', error })
      reload() // a plan may have been added before the failure
    }
  }

  const busy = action.status === 'busy' || action.status === 'starting'
  return (
    <section aria-label="Schedule">
      <PageHeader title="Schedule">
        Plan practice sessions and see which memories are due for another visit. No reminders are sent.
      </PageHeader>
      {action.status === 'error' && <ErrorState error={action.error} />}
      <div className="schedule">
        <Async result={suggestion} loadingLabel="Working out the next date…">
          {(s) => <Suggested suggestion={s} onStart={start} starting={action.status === 'starting'} />}
        </Async>
        <section aria-labelledby="plans-title" className="schedule__plans">
          <h3 id="plans-title">Planned sessions</h3>
          <Async
            result={plans}
            loadingLabel="Loading the schedule…"
            skeleton={{ lines: 3 }}
            emptyTitle="Nothing planned"
            emptyIcon="schedule"
            empty="Add a session below, or start one now."
          >
            {(all) => {
              const upcoming = all.filter((p) => p.status === 'scheduled')
              const past = all.filter((p) => p.status !== 'scheduled').reverse()
              return (
                <>
                  {upcoming.length === 0 ? (
                    <Empty title="Nothing planned" icon="schedule">
                      Add a session below, or start one now.
                    </Empty>
                  ) : (
                    <ul className="plans">
                      {upcoming.map((p) => (
                        <PlanRow key={p.id} plan={p} onStart={start} onChange={change} busy={busy} />
                      ))}
                    </ul>
                  )}
                  {past.length > 0 && (
                    <details className="plans__past">
                      <summary>Done and cancelled ({past.length})</summary>
                      <ul className="plans">
                        {past.map((p) => (
                          <PlanRow key={p.id} plan={p} />
                        ))}
                      </ul>
                    </details>
                  )}
                </>
              )
            }}
          </Async>
        </section>
        {(suggestion.data || suggestion.error) && (
          <AddForm familyId={familyId} defaultDate={suggestion.data?.suggested_date || localToday()} onAdded={reload} />
        )}
      </div>
    </section>
  )
}
