import { useCallback, useState } from 'react'
import { api, mediaUrl } from '../api.js'
import { useApi } from '../useApi.js'
import { Async } from '../components/States.jsx'
import { Badge } from '../components/Badge.jsx'
import { Card } from '../components/Card.jsx'
import { FactBadge } from '../components/FactBadge.jsx'
import { PageHeader } from '../components/PageHeader.jsx'
import { Sheet } from '../components/Sheet.jsx'
import { plural } from './practice.js'

const PERIOD_LABELS = {
  childhood: 'Childhood',
  young_adult: 'Young adult',
  midlife: 'Midlife',
  recent: 'Recent years',
  unknown: 'Undated',
}

const FIELD_LABELS = { date: 'When', place: 'Where', person: 'Who', detail: 'Detail' }

const SOURCE_LABELS = {
  family_upload: 'from family',
  transcript: 'from voice note',
  vlm: 'from photo model',
  llm_inferred: 'AI inferred',
}

// The memory's own date and place can be a model guess (nobody typed one); say so unless a
// family member gave that value, the same rule as the search chunk's Place line.
function unverifiedMark(memory, field, value) {
  const { verified, conflicts } = memory.facts
  const given =
    verified.some((f) => f.field === field && f.value === value) ||
    conflicts.some((c) => c.field === field && c.facts.some((f) => f.value === value))
  return value && !given ? ' (unverified)' : ''
}

function formatDate(value) {
  if (!value) return 'Date unknown'
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
  const [y, m, d] = value.split('-')
  if (d) return `${months[+m - 1]} ${+d}, ${y}`
  if (m) return `${months[+m - 1]} ${y}`
  return value.endsWith('s') ? `the ${value}` : value
}

// Two different doubts: nobody in the family put this person in the memory (a guess), or the
// family did but the name matches no one we know yet.
function personDoubt(p) {
  if (p.verified === false) return { mark: ' (unverified)', title: 'Not named by a family member' }
  if (p.needs_confirmation) return { mark: ' ?', title: 'Needs confirmation by the family', hidden: true }
  return null
}

function PeopleChips({ people }) {
  return (
    <ul className="chips" aria-label="People">
      {people.map((p) => {
        const doubt = personDoubt(p)
        return (
          <li
            key={p.id}
            className={`chip ${p.is_focal ? 'chip--focal' : ''} ${doubt ? 'chip--unsure' : ''}`}
            title={doubt?.title}
          >
            {p.name}
            {doubt && <span aria-hidden={doubt.hidden}>{doubt.mark}</span>}
          </li>
        )
      })}
    </ul>
  )
}

function FactList({ facts, kind }) {
  return (
    <ul className={`facts facts--${kind}`}>
      {facts.map((f) => (
        <li key={f.id}>
          <span className="facts__field">{FIELD_LABELS[f.field] || f.field}</span>
          <span className="facts__value">{f.value}</span>
          <span className="facts__source">
            {SOURCE_LABELS[f.source]}
            {f.source_person ? `, ${f.source_person}` : ''}
          </span>
        </li>
      ))}
    </ul>
  )
}

function VoiceNote({ item }) {
  return (
    <div className="voice">
      <audio controls preload="none" src={mediaUrl(item.url)}>
        Your browser cannot play this voice note.
      </audio>
      {item.transcript && <blockquote className="voice__transcript">“{item.transcript}”</blockquote>}
      {item.speech_rate_wpm != null && (
        <dl className="voice__features" aria-label="Voice features">
          <div>
            <dt>Pace</dt>
            <dd>{Math.round(item.speech_rate_wpm)} wpm</dd>
          </div>
          <div>
            <dt>Pauses</dt>
            <dd>{item.pause_count}</dd>
          </div>
          <div>
            <dt>Longest pause</dt>
            <dd>{(item.max_pause_ms / 1000).toFixed(1)} s</dd>
          </div>
          {item.low_confidence && (
            <div>
              <dt>Transcript</dt>
              <dd>low confidence</dd>
            </div>
          )}
        </dl>
      )}
      <p className="fineprint">Speech features are descriptive only, not a health measure.</p>
    </div>
  )
}

export function MemoryDetail({ memory }) {
  const { verified, unverified, conflicts } = memory.facts
  const photos = memory.media.filter((m) => m.kind === 'photo')
  const voices = memory.media.filter((m) => m.kind === 'audio')
  return (
    <div className="detail">
      <p className="memory__period">
        {PERIOD_LABELS[memory.life_period]}, {formatDate(memory.approx_date)}
        {unverifiedMark(memory, 'date', memory.approx_date)}
        {memory.place ? `, ${memory.place}${unverifiedMark(memory, 'place', memory.place)}` : ''}
      </p>
      {photos[0] && (
        <figure className="print print--detail">
          <img src={mediaUrl(photos[0].url)} alt={photos[0].caption || memory.title} />
        </figure>
      )}
      <PeopleChips people={memory.people} />
      <p className="detail__summary">{memory.summary}</p>
      {photos.length > 1 && (
        <div className="detail__prints">
          {photos.map((p) => (
            <figure key={p.id} className="print print--small">
              <img src={mediaUrl(p.url)} alt={p.caption || 'Family photo'} loading="lazy" />
              <figcaption>shared by {p.uploader}</figcaption>
            </figure>
          ))}
        </div>
      )}
      {conflicts.length > 0 && (
        <section className="detail__block detail__block--conflict">
          <h4>
            <FactBadge kind="conflict" />
          </h4>
          {conflicts.map((c) => (
            <div key={c.conflict_group} className="conflict">
              <p>
                Relatives remember the <strong>{FIELD_LABELS[c.field]?.toLowerCase() || c.field}</strong>{' '}
                differently. Both answers are kept; nothing is changed automatically.
              </p>
              <ul>
                {c.facts.map((f) => (
                  <li key={f.id}>
                    <strong>{f.value}</strong> — {f.source_person || 'a family member'}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </section>
      )}
      <section className="detail__block">
        <h4>
          <FactBadge kind="verified" /> <span className="detail__hint">what the family told us</span>
        </h4>
        {verified.length ? <FactList facts={verified} kind="verified" /> : <p className="muted">None yet.</p>}
      </section>
      {unverified.length > 0 && (
        <section className="detail__block">
          <h4>
            <FactBadge kind="unverified" /> <span className="detail__hint">model suggestions, never used as fact</span>
          </h4>
          <FactList facts={unverified} kind="unverified" />
        </section>
      )}
      {photos
        .filter((p) => p.setting)
        .slice(0, 1)
        .map((p) => (
          <section key={p.id} className="detail__block">
            <h4>
              <FactBadge kind="unverified" /> <span className="detail__hint">what the photo model sees</span>
            </h4>
            <p className="scene">
              {p.setting}. {p.activities?.join(', ')}. Mood: {p.mood}. Era: {p.approx_era}.
            </p>
          </section>
        ))}
      {voices.map((v) => (
        <section key={v.id} className="detail__block">
          <h4>Voice note from {v.uploader}</h4>
          <VoiceNote item={v} />
        </section>
      ))}
    </div>
  )
}

function MemoryCard({ memory, onOpen, index }) {
  const photo = memory.media.find((m) => m.kind === 'photo')
  const { verified, unverified, conflicts } = memory.facts
  return (
    <article className="memory" style={{ '--i': index }}>
      <button type="button" className="memory__head" onClick={onOpen} aria-haspopup="dialog">
        <figure className="print" style={{ '--tilt': `${((index * 37) % 7) - 3}deg` }}>
          {photo ? (
            <img src={mediaUrl(photo.url)} alt={photo.caption || memory.title} loading="lazy" />
          ) : (
            <div className="print__blank" />
          )}
        </figure>
        <div className="memory__text">
          <span className="memory__period">
            {PERIOD_LABELS[memory.life_period]}, {formatDate(memory.approx_date)}
            {unverifiedMark(memory, 'date', memory.approx_date)}
          </span>
          <h3>{memory.title}</h3>
          {memory.place && (
            <p className="memory__place">
              {memory.place}
              {unverifiedMark(memory, 'place', memory.place)}
            </p>
          )}
          <PeopleChips people={memory.people} />
          <div className="memory__badges">
            <FactBadge kind="verified" count={verified.length} />
            {unverified.length > 0 && <FactBadge kind="unverified" count={unverified.length} />}
            {conflicts.length > 0 && <FactBadge kind="conflict" count={conflicts.length} />}
          </div>
        </div>
      </button>
    </article>
  )
}

function PeoplePanel({ familyId }) {
  const load = useCallback(() => api.people(familyId), [familyId])
  const people = useApi(load)
  return (
    <Card as="aside" tone="sunken" className="people" aria-label="People in this family">
      <h3>Family</h3>
      <Async result={people} emptyTitle="No people yet" emptyIcon="family">
        {(list) => {
          const confirmed = list.filter((p) => !p.needs_confirmation)
          const unsure = list.filter((p) => p.needs_confirmation)
          return (
            <>
              <ul className="people__list">
                {confirmed.map((p) => (
                  <li key={p.id}>
                    <span className="people__name">
                      {p.canonical_name}
                      {p.is_focal && <Badge tone="accent">focus</Badge>}
                    </span>
                    <span className="people__meta">
                      {p.is_focal ? 'the person we are remembering with' : p.relationship_to_focal}
                      {p.birth_year ? `, born ${p.birth_year}` : ''}
                    </span>
                    {p.aliases.length > 0 && (
                      <span className="people__aliases">also called {p.aliases.join(', ')}</span>
                    )}
                  </li>
                ))}
              </ul>
              {unsure.length > 0 && (
                <>
                  <h4 className="people__unsure-title">Needs confirmation</h4>
                  <p className="fineprint">
                    Mentioned in an upload but not matched to anyone. A family member should confirm who this is.
                  </p>
                  <ul className="people__list people__list--unsure">
                    {unsure.map((p) => (
                      <li key={p.id}>
                        <span className="people__name">{p.canonical_name} ?</span>
                        <span className="people__meta">
                          {p.memories ? `in ${plural(p.memories, 'memory', 'memories')}` : 'not in any memory yet'}
                        </span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </>
          )
        }}
      </Async>
    </Card>
  )
}

export default function GraphTab({ familyId }) {
  const load = useCallback(() => api.memories(familyId), [familyId])
  const memories = useApi(load)
  const [openId, setOpenId] = useState(null)
  const open = memories.data?.find((m) => m.id === openId)

  return (
    <div className="graph">
      <section className="graph__main" aria-label="Memories">
        <PageHeader title="Memories">
          <p>
            Every memory, the people in it, and where each detail came from. Only details a family member supplied are
            marked verified.
          </p>
          <div className="legend">
            <FactBadge kind="verified" /> <FactBadge kind="unverified" /> <FactBadge kind="conflict" />
          </div>
        </PageHeader>
        <Async
          result={memories}
          loadingLabel="Gathering memories…"
          skeleton={{ variant: 'card', count: 3, lines: 3 }}
          emptyTitle="No memories yet"
          empty="Upload a photo with a few notes to start this family's memories."
        >
          {(list) => (
            <div className="memories">
              {list.map((m, i) => (
                <MemoryCard key={m.id} memory={m} index={i} onOpen={() => setOpenId(m.id)} />
              ))}
            </div>
          )}
        </Async>
      </section>
      <PeoplePanel familyId={familyId} />
      {open && (
        <Sheet title={open.title} onClose={() => setOpenId(null)}>
          <MemoryDetail memory={open} />
        </Sheet>
      )}
    </div>
  )
}
