import { useCallback, useState } from 'react'
import { api, mediaUrl } from '../api.js'
import { useApi } from '../useApi.js'
import { Async, ErrorState } from '../components/States.jsx'
import { Button } from '../components/Button.jsx'
import { Card } from '../components/Card.jsx'
import { PageHeader } from '../components/PageHeader.jsx'
import { SegmentedControl } from '../components/SegmentedControl.jsx'
import { useToast } from '../components/toastContext.js'

const OUTCOMES = [
  { value: 'unaided', label: 'Remembered on their own' },
  { value: 'hinted', label: 'Remembered with a hint' },
  { value: 'missed', label: 'Did not remember today' },
]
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
  const [revealed, setRevealed] = useState(cue.start_hint_level ?? 0)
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
        hint_level: revealed,
        outcome,
        resonance,
        response_latency_ms: Date.now() - shownAt,
      })
      toast('Saved')
      onRecorded()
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
          <Button variant="secondary" onClick={() => setRevealed(revealed + 1)}>
            Show the next hint
          </Button>
        )}
        <SegmentedControl
          legend="What happened?"
          name="outcome"
          layout="stack"
          options={OUTCOMES}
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

export default function SessionTab({ familyId }) {
  const [session, setSession] = useState(null)
  const [count, setCount] = useState(0)
  const [starting, setStarting] = useState({ status: 'idle' })
  const [mode, setMode] = useState('baseline')
  const sessionId = session ? session.id : null
  // 404: no memories with verified facts yet. 409: every memory was cued this session.
  // Both show the empty state.
  const loadCue = useCallback(
    () =>
      api
        .nextCue(familyId, mode, sessionId)
        .catch((e) => ([404, 409].includes(e.status) ? null : Promise.reject(e))),
    [familyId, mode, sessionId],
  )
  const cue = useApi(loadCue)

  async function start() {
    setStarting({ status: 'starting' })
    try {
      setSession(await api.startSession(familyId, mode))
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
