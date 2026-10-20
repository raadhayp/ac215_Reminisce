import { useCallback, useState } from 'react'
import { api, mediaUrl } from '../api.js'
import { useApi } from '../useApi.js'
import { Async, ErrorState } from '../components/States.jsx'

const OUTCOMES = [
  { value: 'unaided', label: 'Remembered on their own' },
  { value: 'hinted', label: 'Remembered with a hint' },
  { value: 'missed', label: 'Did not remember today' },
]
const RESONANCE = ['high', 'medium', 'low']

function CueCard({ cue, familyId, session, onRecorded }) {
  const [revealed, setRevealed] = useState(0)
  const [outcome, setOutcome] = useState(null)
  const [resonance, setResonance] = useState(null)
  const [saving, setSaving] = useState({ status: 'idle' })
  const [shownAt] = useState(() => Date.now())

  async function record() {
    setSaving({ status: 'saving' })
    try {
      await api.recordAttempt(familyId, session.id, {
        event_id: cue.event_id,
        hint_level: revealed,
        outcome,
        resonance,
        response_latency_ms: Date.now() - shownAt,
      })
      onRecorded()
    } catch (error) {
      setSaving({ status: 'error', error })
    }
  }

  return (
    <div className="cue">
      <figure className="print print--hero">
        {cue.photo_url ? <img src={mediaUrl(cue.photo_url)} alt="A family photo" /> : <div className="print__blank" />}
      </figure>
      <div className="cue__side">
        <p className="cue__position">
          Memory {cue.position} of {cue.total}
          <span className="observer-only"> · observer note: {cue.title}</span>
        </p>
        <ol className="ladder">
          {cue.hints.map((h) => (
            <li key={h.level} className={h.level <= revealed ? 'is-shown' : ''} aria-hidden={h.level > revealed}>
              <span className="ladder__level">{h.level === 0 ? 'Open' : `Hint ${h.level}`}</span>
              <span className="ladder__text">{h.level <= revealed ? h.text : '· · ·'}</span>
            </li>
          ))}
        </ol>
        {revealed < 3 && (
          <button type="button" className="btn btn--quiet" onClick={() => setRevealed(revealed + 1)}>
            Show the next hint
          </button>
        )}
        <fieldset className="choice">
          <legend>What happened?</legend>
          {OUTCOMES.map((o) => (
            <label key={o.value} className={`choice__option ${outcome === o.value ? 'is-on' : ''}`}>
              <input type="radio" name="outcome" value={o.value} onChange={() => setOutcome(o.value)} />
              {o.label}
            </label>
          ))}
        </fieldset>
        <fieldset className="choice choice--row">
          <legend>How much did it resonate?</legend>
          {RESONANCE.map((r) => (
            <label key={r} className={`choice__option ${resonance === r ? 'is-on' : ''}`}>
              <input type="radio" name="resonance" value={r} onChange={() => setResonance(r)} />
              {r}
            </label>
          ))}
        </fieldset>
        {saving.status === 'error' && <ErrorState error={saving.error} />}
        <button
          type="button"
          className="btn btn--primary"
          disabled={!outcome || saving.status === 'saving'}
          onClick={record}
        >
          {saving.status === 'saving' ? 'Saving…' : 'Save and continue'}
        </button>
      </div>
    </div>
  )
}

export default function SessionTab({ familyId }) {
  const [session, setSession] = useState(null)
  const [count, setCount] = useState(0)
  const [starting, setStarting] = useState({ status: 'idle' })
  // A 404 means the family has no memories with verified facts yet: show the empty state.
  const loadCue = useCallback(
    () => api.nextCue(familyId).catch((e) => (e.status === 404 ? null : Promise.reject(e))),
    [familyId],
  )
  const cue = useApi(loadCue)

  async function start() {
    setStarting({ status: 'starting' })
    try {
      setSession(await api.startSession(familyId))
      setStarting({ status: 'idle' })
    } catch (error) {
      setStarting({ status: 'error', error })
    }
  }

  async function end() {
    await api.endSession(familyId, session.id).catch(() => {})
    setSession(null)
    setCount(0)
  }

  return (
    <section className="session" aria-label="Baseline recall session">
      <div className="baseline-banner">
        <strong>Baseline preview</strong> — a fixed hint ladder built only from verified family facts, with memories in
        a fixed order. This is the comparison point for the adaptive session coming in Milestone 3.
      </div>
      <div className="section-head">
        <h2>Remember together</h2>
        <p>
          Sit with the person, show the photo, and reveal hints only if they want one. There are no wrong answers — never
          correct them. Stop whenever they are tired or upset.
        </p>
      </div>
      {!session ? (
        <div className="session__start">
          {starting.status === 'error' && <ErrorState error={starting.error} />}
          <button type="button" className="btn btn--primary" onClick={start} disabled={starting.status === 'starting'}>
            Start a session
          </button>
        </div>
      ) : (
        <>
          <div className="session__bar">
            <span>
              {count} {count === 1 ? 'memory' : 'memories'} recorded this session
            </span>
            <button type="button" className="btn btn--quiet" onClick={end}>
              End session
            </button>
          </div>
          <Async
            result={cue}
            loadingLabel="Choosing a memory…"
            emptyTitle="No memories to revisit yet"
            empty="Add a memory with a few details first."
          >
            {(c) => (
              <CueCard
                key={`${c.event_id}-${count}`}
                cue={c}
                familyId={familyId}
                session={session}
                onRecorded={() => {
                  setCount(count + 1)
                  cue.reload()
                }}
              />
            )}
          </Async>
        </>
      )}
    </section>
  )
}
