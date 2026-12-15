import { useCallback, useEffect, useRef, useState } from 'react'
import { api, mediaUrl } from '../api.js'
import { useApi } from '../useApi.js'
import { Async, ErrorState } from '../components/States.jsx'
import { Button } from '../components/Button.jsx'
import { Card } from '../components/Card.jsx'
import { PageHeader } from '../components/PageHeader.jsx'
import { SegmentedControl } from '../components/SegmentedControl.jsx'
import { useToast } from '../components/toastContext.js'
import { plural } from './practice.js'

const OUTCOMES = [
  { value: 'unaided', label: 'Remembered on their own' },
  { value: 'hinted', label: 'Remembered with a hint' },
  { value: 'missed', label: 'Did not remember today' },
]

// The recorded hint level must agree with the outcome: "on their own" only before any hint
// was shown, "with a hint" only once one was.
const outcomesAt = (level) => OUTCOMES.filter((o) => (level === 0 ? o.value !== 'hinted' : o.value !== 'unaided'))
const RESONANCE = [
  { value: 'high', label: 'High' },
  { value: 'medium', label: 'Medium' },
  { value: 'low', label: 'Low' },
]

const MODES = [
  { value: 'baseline', label: 'Baseline', hint: 'Fixed order. Every memory starts at the open prompt.' },
  { value: 'adaptive', label: 'Adaptive', hint: 'The recall model picks the memory to cue next.' },
]

// What the adaptive policy decided, for the observer: predicted p, start hint, model version.
function ModelNote({ cue }) {
  if (cue.mode !== 'adaptive') return null
  if (cue.policy === 'baseline_fallback') {
    return <p className="model-note">Recall model unavailable: this cue comes from the baseline order.</p>
  }
  return (
    <p className="model-note">
      Predicted chance of remembering unaided: <strong>{Math.round(cue.p * 100)}%</strong>. Starts at{' '}
      {cue.start_hint_level === 0 ? 'the open prompt' : `hint ${cue.start_hint_level}`}. Model{' '}
      <code>{cue.model_version}</code>
    </p>
  )
}

function CueCard({ cue, familyId, session, onRecorded }) {
  const startLevel = cue.start_hint_level ?? 0
  const [revealed, setRevealed] = useState(startLevel)
  const [outcome, setOutcome] = useState(null)
  const [resonance, setResonance] = useState(null)
  const [saving, setSaving] = useState({ status: 'idle' })
  const [shownAt] = useState(() => Date.now())
  const toast = useToast()

  async function record() {
    setSaving({ status: 'saving' })
    try {
      await api.recordAttempt(familyId, session.id, {
        event_id: cue.event_id,
        start_hint_level: startLevel,
        hint_level: revealed,
        outcome,
        resonance,
        response_latency_ms: Date.now() - shownAt,
      })
      toast('Saved')
      onRecorded(outcome)
    } catch (error) {
      setSaving({ status: 'error', error })
    }
  }

  return (
    <Card className="cue">
      <figure className="print print--hero">
        {cue.photo_url ? <img src={mediaUrl(cue.photo_url)} alt="A family photo" /> : <div className="print__blank" />}
      </figure>
      <div className="cue__side">
        <p className="cue__position">
          Memory {cue.position} of {cue.total}
          <span className="observer-only">Observer note: {cue.title}</span>
        </p>
        <ModelNote cue={cue} />
        <ol className="ladder">
          {cue.hints.map((h) => (
            <li key={h.level} className={h.level <= revealed ? 'is-shown' : ''} aria-hidden={h.level > revealed}>
              <span className="ladder__level">{h.level === 0 ? 'Open' : `Hint ${h.level}`}</span>
              <span className="ladder__text">{h.level <= revealed ? h.text : '· · ·'}</span>
            </li>
          ))}
        </ol>
        {revealed < 3 && (
          <Button
            variant="secondary"
            onClick={() => {
              setRevealed(revealed + 1)
              if (outcome === 'unaided') setOutcome(null) // a hint was shown after all
            }}
          >
            Show the next hint
          </Button>
        )}
        <SegmentedControl
          legend="What happened?"
          name="outcome"
          layout="stack"
          options={outcomesAt(revealed)}
          value={outcome}
          onChange={setOutcome}
        />
        <SegmentedControl
          legend="How much did it resonate?"
          name="resonance"
          options={RESONANCE}
          value={resonance}
          onChange={setResonance}
        />
        {saving.status === 'error' && <ErrorState error={saving.error} />}
        <Button
          variant="primary"
          size="lg"
          disabled={!outcome}
          busy={saving.status === 'saving'}
          busyLabel="Saving…"
          onClick={record}
        >
          Save and continue
        </Button>
      </div>
    </Card>
  )
}

/**
 * End the running session when the view goes away (tab switch, family switch, page closed), so
 * an abandoned session does not stay open. Best effort: errors are ignored. The end is
 * deferred one tick, so React's development double-mount does not end a session it keeps.
 */
function useEndOnLeave(familyId, session) {
  const current = useRef(session)
  const alive = useRef(false)
  useEffect(() => {
    current.current = session
  }, [session])
  useEffect(() => {
    alive.current = true
    const endNow = (reason) => {
      const s = current.current
      if (!s) return
      current.current = null
      api.endSession(familyId, s.id, { reason, keepalive: true }).catch(() => {})
    }
    const onPageHide = () => endNow('page closed')
    window.addEventListener('pagehide', onPageHide)
    return () => {
      alive.current = false
      window.removeEventListener('pagehide', onPageHide)
      setTimeout(() => !alive.current && endNow('left the session view'), 0)
    }
  }, [familyId])
}

/**
 * `initialSession` is a session started elsewhere (Schedule's "Start now"); it is taken over
 * once, and `onSessionTaken` tells the parent to forget it.
 */
export default function SessionTab({ familyId, initialSession = null, onSessionTaken }) {
  const [session, setSession] = useState(initialSession)
  const [outcomes, setOutcomes] = useState([]) // one per memory recorded this session
  const [ended, setEnded] = useState(null) // the outcomes of the session just ended
  const count = outcomes.length
  const [starting, setStarting] = useState({ status: 'idle' })
  const [mode, setMode] = useState(initialSession?.kind || 'baseline')
  const sessionId = session ? session.id : null
  useEndOnLeave(familyId, session)
  useEffect(() => {
    if (initialSession) onSessionTaken?.()
  }, [initialSession, onSessionTaken])
  // No cue is fetched until a session is running. 404: no memories with verified facts yet.
  // 409: every memory was cued this session. Both show the empty state.
  const loadCue = useCallback(
    () =>
      sessionId
        ? api
            .nextCue(familyId, mode, sessionId)
            .catch((e) => ([404, 409].includes(e.status) ? null : Promise.reject(e)))
        : Promise.resolve(null),
    [familyId, mode, sessionId],
  )
  const cue = useApi(loadCue)

  async function start() {
    setStarting({ status: 'starting' })
    try {
      setSession(await api.startSession(familyId, mode))
      setEnded(null)
      setStarting({ status: 'idle' })
    } catch (error) {
      setStarting({ status: 'error', error })
    }
  }

  async function end() {
    await api.endSession(familyId, session.id).catch(() => {})
    setSession(null)
    setEnded(outcomes)
    setOutcomes([])
  }

  return (
    <section className="session" aria-label="Recall session">
      <PageHeader title="Remember together">
        Sit with the person, show the photo, and reveal hints only if they want one. There are no wrong answers, so never
        correct them. Stop whenever they are tired or upset.
      </PageHeader>
      <p className="banner">
        Hints are built only from verified family facts.{' '}
        <strong>{MODES.find((m) => m.value === mode).label}</strong>: {MODES.find((m) => m.value === mode).hint}
      </p>
      {!session ? (
        <Card className="session__start">
          {ended && (
            <p className="session__summary" role="status">
              <strong>Session ended.</strong> {plural(ended.length, 'memory', 'memories')} recorded:{' '}
              {ended.filter((o) => o === 'unaided').length} on their own,{' '}
              {ended.filter((o) => o === 'hinted').length} with a hint,{' '}
              {ended.filter((o) => o === 'missed').length} not today.
            </p>
          )}
          <SegmentedControl
            legend="Session type"
            name="mode"
            layout="stack"
            options={MODES}
            value={mode}
            onChange={setMode}
          />
          {starting.status === 'error' && <ErrorState error={starting.error} />}
          <Button
            variant="primary"
            size="lg"
            icon="session"
            onClick={start}
            busy={starting.status === 'starting'}
            busyLabel="Starting…"
          >
            Start a session
          </Button>
        </Card>
      ) : (
        <>
          <div className="session__bar">
            <span aria-live="polite">
              {count} {count === 1 ? 'memory' : 'memories'} recorded this session
            </span>
            <Button variant="quiet" onClick={end}>
              End session
            </Button>
          </div>
          <Async
            result={cue}
            loadingLabel="Choosing a memory…"
            emptyIcon="session"
            emptyTitle="Nothing more to revisit in this session"
            empty="Every memory has been cued, or none has details yet. End the session and start another later."
          >
            {(c) => (
              <CueCard
                key={`${c.event_id}-${count}`}
                cue={c}
                familyId={familyId}
                session={session}
                onRecorded={(outcome) => {
                  setOutcomes([...outcomes, outcome])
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
