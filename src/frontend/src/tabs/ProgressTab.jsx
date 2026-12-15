import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { Async, Empty } from '../components/States.jsx'
import { Badge } from '../components/Badge.jsx'
import { Button } from '../components/Button.jsx'
import { Card } from '../components/Card.jsx'
import { PageHeader } from '../components/PageHeader.jsx'
import { Sheet } from '../components/Sheet.jsx'
import { outcomeLabel, pct, plural, practisedAgo, shortDate } from './practice.js'
import './practice.css'

const KIND = { baseline: 'Baseline', adaptive: 'Adaptive' }
const RECENT_CARDS = 4

function Stats({ summary }) {
  const items = [
    ['Recall support score', pct(summary.recall_score), 'Full credit on their own, less with each hint'],
    ['On their own', pct(summary.unaided_rate), 'Memories recalled before any hint'],
    ['Mean hint level', summary.mean_hint_level?.toFixed(1) ?? '—', 'From 0 (open prompt) to 3'],
    ['Practice sessions', summary.sessions, `${plural(summary.cues, 'memory prompt')} in all`],
    ['Memories practised', `${summary.memories_practised} of ${summary.memories}`, 'At least once'],
    ['Due again', summary.memories_overdue, 'Not practised in the last 4 sessions'],
  ]
  return (
    <dl className="stats">
      {items.map(([label, value, hint]) => (
        <div key={label} className="stats__item">
          <dt>{label}</dt>
          <dd className="stats__value">{value}</dd>
          <dd className="stats__hint">{hint}</dd>
        </div>
      ))}
    </dl>
  )
}

const SERIES = [
  { key: 'recall_score', label: 'Recall support score', className: 'trend__line--a' },
  { key: 'unaided_rate', label: 'On their own', className: 'trend__line--b' },
]

/** Recall support over sessions: a small inline SVG chart, with the same numbers as a table. */
function TrendChart({ sessions }) {
  const titleId = useId()
  const descId = useId()
  // Drawn at the card's own width (1:1), so it fills the card without stretching marks or text.
  const figure = useRef(null)
  const [w, setW] = useState(320)
  useEffect(() => {
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(([e]) => setW(Math.max(320, Math.round(e.contentRect.width))))
    ro.observe(figure.current)
    return () => ro.disconnect()
  }, [])
  const [h, pad] = [140, { l: 44, r: 10, t: 12, b: 24 }] // room for the "100%" label
  const x = (i) => pad.l + (sessions.length === 1 ? (w - pad.l - pad.r) / 2 : (i * (w - pad.l - pad.r)) / (sessions.length - 1))
  const y = (v) => pad.t + (1 - v) * (h - pad.t - pad.b)
  const first = sessions[0]
  const last = sessions.at(-1)
  const desc =
    sessions.length > 1
      ? `Recall support score was ${pct(first.recall_score)} in session 1 and ${pct(last.recall_score)} in session ${last.number}. ` +
        `On their own: ${pct(first.unaided_rate)} then ${pct(last.unaided_rate)}.`
      : `One session so far: recall support score ${pct(last.recall_score)}, on their own ${pct(last.unaided_rate)}.`
  return (
    <figure className="trend" ref={figure}>
      <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-labelledby={titleId} aria-describedby={descId}>
        <title id={titleId}>Recall support over practice sessions</title>
        <desc id={descId}>{desc}</desc>
        {[0, 0.5, 1].map((v) => (
          <g key={v}>
            <line className="trend__grid" x1={pad.l} x2={w - pad.r} y1={y(v)} y2={y(v)} />
            <text className="trend__axis" x={pad.l - 6} y={y(v) + 4} textAnchor="end">
              {v * 100}%
            </text>
          </g>
        ))}
        {sessions.map((s, i) => (
          <text key={s.session_id} className="trend__axis" x={x(i)} y={h - 6} textAnchor="middle">
            {s.number}
          </text>
        ))}
        {SERIES.map((ser) => (
          <g key={ser.key} className={ser.className}>
            <polyline points={sessions.map((s, i) => `${x(i)},${y(s[ser.key])}`).join(' ')} />
            {sessions.map((s, i) =>
              ser.key === 'recall_score' ? (
                <circle key={s.session_id} cx={x(i)} cy={y(s[ser.key])} r="3.5" />
              ) : (
                <rect key={s.session_id} x={x(i) - 3} y={y(s[ser.key]) - 3} width="6" height="6" />
              ),
            )}
          </g>
        ))}
      </svg>
      <figcaption>
        <ul className="trend__legend">
          {SERIES.map((ser) => (
            <li key={ser.key} className={ser.className}>
              <span className="trend__key" aria-hidden="true" />
              {ser.label}
            </li>
          ))}
        </ul>
        <span className="fineprint">Session number along the bottom.</span>
      </figcaption>
      <details className="trend__table">
        <summary>Show the numbers as a table</summary>
        <table>
          <caption className="sr-only">Recall support per practice session</caption>
          <thead>
            <tr>
              <th scope="col">Session</th>
              <th scope="col">Date</th>
              <th scope="col">Score</th>
              <th scope="col">On their own</th>
              <th scope="col">Mean hint</th>
            </tr>
          </thead>
          <tbody>
            {sessions.map((s) => (
              <tr key={s.session_id}>
                <th scope="row">{s.number}</th>
                <td>{shortDate(s.started_at)}</td>
                <td>{pct(s.recall_score)}</td>
                <td>{pct(s.unaided_rate)}</td>
                <td>{s.mean_hint_level.toFixed(1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  )
}

function SessionCard({ s }) {
  const resonance =
    s.resonance_rated > 0
      ? `high ${pct(s.resonance_high)}, medium ${pct(s.resonance_medium)}, low ${pct(s.resonance_low)}`
      : 'not rated'
  return (
    <Card as="article" className="report" aria-labelledby={`report-${s.session_id}`}>
      <header className="report__head">
        <h4 id={`report-${s.session_id}`}>Session {s.number}</h4>
        <span className="report__meta">
          {shortDate(s.started_at)} · {KIND[s.kind] || s.kind}
        </span>
      </header>
      <p className="report__lead">{plural(s.cues, 'memory', 'memories')} practised</p>
      <dl className="report__grid">
        <div>
          <dt>Recall support score</dt>
          <dd>{pct(s.recall_score)}</dd>
        </div>
        <div>
          <dt>On their own</dt>
          <dd>{pct(s.unaided_rate)}</dd>
        </div>
        <div>
          <dt>Mean hint level</dt>
          <dd>{s.mean_hint_level.toFixed(1)}</dd>
        </div>
        <div>
          <dt>Response time</dt>
          <dd>{s.median_latency_ms == null ? '—' : `${Math.round(s.median_latency_ms / 1000)} s`}</dd>
        </div>
        <div className="report__wide">
          <dt>Resonance</dt>
          <dd>{resonance}</dd>
        </div>
        <div className="report__wide">
          <dt>Memories covered (last 5 sessions)</dt>
          <dd>{pct(s.coverage_share)}</dd>
        </div>
      </dl>
    </Card>
  )
}

function SessionCards({ sessions }) {
  const [all, setAll] = useState(false)
  const newest = [...sessions].reverse()
  const shown = all ? newest : newest.slice(0, RECENT_CARDS)
  return (
    <>
      <div className="reports">
        {shown.map((s) => (
          <SessionCard key={s.session_id} s={s} />
        ))}
      </div>
      {newest.length > RECENT_CARDS && (
        <Button variant="quiet" onClick={() => setAll(!all)} aria-expanded={all}>
          {all ? 'Show the latest sessions only' : `Show all ${newest.length} sessions`}
        </Button>
      )}
    </>
  )
}

function MemoryHistory({ familyId, eventId }) {
  const load = useCallback(() => api.memoryHistory(familyId, eventId), [familyId, eventId])
  const history = useApi(load)
  return (
    <Async result={history} loadingLabel="Loading practice history…">
      {(m) => (
        <div className="history">
          <p className="history__since">{practisedAgo(m.sessions_since_cued)}</p>
          <p className="model-note">
            {m.p == null ? (
              'No prediction right now: the recall model is unavailable or has nothing for this memory.'
            ) : (
              <>
                Predicted chance of remembering it on their own now: <strong>{pct(m.p)}</strong>
              </>
            )}
          </p>
          {m.attempts.length === 0 ? (
            <p className="muted">{m.message}</p>
          ) : (
            <ol className="history__list" aria-label="Practice attempts, oldest first">
              {m.attempts.map((a) => (
                <li key={`${a.session_id}-${a.at}`}>
                  <span className="history__when">
                    Session {a.session_number} · {shortDate(a.at)}
                  </span>
                  <span className="history__what">{outcomeLabel(a.outcome, a.hint_level)}</span>
                  <span className="history__res">{a.resonance ? `${a.resonance} resonance` : 'resonance not rated'}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </Async>
  )
}

function MemoryTable({ familyId, memories, sessions }) {
  const [open, setOpen] = useState(null)
  return (
    <>
      <ul className="memlist">
        {memories.map((m) => (
          <li key={m.event_id}>
            <button type="button" className="memlist__row" aria-haspopup="dialog" onClick={() => setOpen(m)}>
              <span className="memlist__title">{m.title}</span>
              <span className="memlist__meta">
                {m.sessions_since_cued == null
                  ? 'Not practised yet'
                  : `Last practised in session ${sessions - m.sessions_since_cued + 1} of ${sessions} · ${outcomeLabel(m.last_outcome, m.last_hint_level).toLowerCase()}`}
              </span>
              {m.overdue && (
                <Badge tone="accent" icon="schedule">
                  Due
                </Badge>
              )}
            </button>
          </li>
        ))}
      </ul>
      {open && (
        <Sheet title={open.title} onClose={() => setOpen(null)}>
          <MemoryHistory familyId={familyId} eventId={open.event_id} />
        </Sheet>
      )}
    </>
  )
}

export default function ProgressTab({ familyId }) {
  const load = useCallback(() => api.progress(familyId), [familyId])
  const progress = useApi(load)
  return (
    <section aria-label="Progress">
      <PageHeader title="Progress">
        How practice sessions have gone, memory by memory. This shows recall support during practice; it is not a
        health measure.
      </PageHeader>
      <Async result={progress} loadingLabel="Loading progress…" skeleton={{ lines: 4 }}>
        {(p) =>
          p.sessions.length === 0 ? (
            <Empty title="No practice sessions yet" icon="progress">
              Start one in the Session view; each memory you practise will show up here.
            </Empty>
          ) : (
            <div className="progress">
              <Stats summary={p.summary} />
              <section aria-labelledby="progress-trend">
                <h3 id="progress-trend">Over time</h3>
                <TrendChart sessions={p.sessions} />
              </section>
              <section aria-labelledby="progress-memories">
                <h3 id="progress-memories">Memory by memory</h3>
                <MemoryTable familyId={familyId} memories={p.memories} sessions={p.summary.sessions} />
              </section>
              <section aria-labelledby="progress-sessions">
                <h3 id="progress-sessions">Session by session</h3>
                <SessionCards sessions={p.sessions} />
              </section>
            </div>
          )
        }
      </Async>
    </section>
  )
}
