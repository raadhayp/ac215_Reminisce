import { useCallback, useState } from 'react'
import { api, mediaUrl } from '../api.js'
import { useApi } from '../useApi.js'
import { Badge } from '../components/Badge.jsx'
import { Button } from '../components/Button.jsx'
import { Card } from '../components/Card.jsx'
import { FactBadge } from '../components/FactBadge.jsx'
import { Field } from '../components/Field.jsx'
import { PageHeader } from '../components/PageHeader.jsx'
import { Async, Empty } from '../components/States.jsx'
import { useToast } from '../components/toastContext.js'

const FIELD_LABELS = { date: 'When', place: 'Where', person: 'Who', detail: 'Detail' }
const SOURCE_PHRASES = {
  vlm: 'The photo model thinks',
  transcript: 'The voice note transcript mentions',
  llm_inferred: 'The AI read this into the notes',
}
// Read after the source phrase: "The photo model thinks the place is: Lake Town".
const FIELD_PHRASES = { date: ' the date is', place: ' the place is', person: ' this person was there' }
const SOURCE_BADGES = { vlm: 'Photo model', transcript: 'Voice note', llm_inferred: 'AI guess' }
const PAST = { reject: 'Marked not right', unsure: 'Not sure yet' }

const reviewerKey = (familyId) => `reminisce.reviewer.${familyId}`

function readReviewer(familyId) {
  try {
    return localStorage.getItem(reviewerKey(familyId)) || ''
  } catch {
    return ''
  }
}

function Section({ id, title, lede, children }) {
  return (
    <section className="review__section" aria-labelledby={id}>
      <h3 id={id}>{title}</h3>
      {lede && <p className="review__lede">{lede}</p>}
      <div className="review__list">{children}</div>
    </section>
  )
}

function Actions({ children }) {
  return <div className="review__actions">{children}</div>
}

function Side({ title, date, place }) {
  return (
    <div className="review__side">
      <strong>{title}</strong>
      <span>{date || 'Date unknown'}</span>
      <span>{place || 'Place unknown'}</span>
    </div>
  )
}

/**
 * The family review queue: details the models suggested, possible duplicate memories,
 * photo/voice checks, disagreements (shown, never resolved) and people to confirm.
 * Every decision is made by a family member chosen from the family's people.
 */
export default function ReviewTab({ familyId }) {
  const toast = useToast()
  const loadQueue = useCallback(() => api.review(familyId), [familyId])
  const loadPeople = useCallback(() => api.people(familyId), [familyId])
  // The media check is optional: hide its section if the endpoint is missing or fails.
  const loadFlags = useCallback(() => api.mediaFlags(familyId).catch(() => []), [familyId])
  const queue = useApi(loadQueue)
  const people = useApi(loadPeople)
  const flags = useApi(loadFlags)
  const [reviewer, setReviewer] = useState(() => readReviewer(familyId))
  const [busy, setBusy] = useState(null)
  const [readOnly, setReadOnly] = useState(null)
  const [mergeInto, setMergeInto] = useState({})

  const known = (people.data || []).filter((p) => !p.needs_confirmation)
  const reviewers = known.filter((p) => !p.is_focal)
  const chosen = reviewers.find((p) => p.id === reviewer)
  const canDecide = Boolean(chosen) && !readOnly
  const nameOf = (id) => (people.data || []).find((p) => p.id === id)?.canonical_name || 'a family member'
  // Only the family member who made a decision can undo it.
  const undoButton = (f) =>
    f.latest_review?.reviewer_person_id === reviewer &&
    button(
      `fact-${f.id}-undo`,
      'Undo',
      () => api.undoReview(familyId, f.id, reviewer),
      'Undone. The detail is back to review.',
      'quiet',
    )

  function chooseReviewer(id) {
    setReviewer(id)
    try {
      localStorage.setItem(reviewerKey(familyId), id)
    } catch {
      // storage can be unavailable (private window); the choice still works for this visit
    }
  }

  async function decide(key, call, message) {
    setBusy(key)
    try {
      await call()
      toast(message)
      queue.reload()
      flags.reload()
      people.reload() // a confirmed or merged person changes the reviewer list
    } catch (error) {
      if (error.status === 403) setReadOnly(error.message)
      else toast(error.message, { tone: 'danger' })
    } finally {
      setBusy(null)
    }
  }

  const button = (key, label, call, message, variant = 'secondary') => (
    <Button
      variant={variant}
      disabled={(key.startsWith('person') ? Boolean(readOnly) : !canDecide) || (busy && busy !== key)}
      busy={busy === key}
      busyLabel="Saving…"
      onClick={() => decide(key, call, message)}
    >
      {label}
    </Button>
  )

  return (
    <section className="review" aria-label="Review">
      <PageHeader title="Review">
        Check what the photo and voice models suggested. Only what a family member confirms becomes a verified fact.
      </PageHeader>

      {readOnly && (
        <p className="banner" role="status">
          {readOnly}
        </p>
      )}

      <Card className="review__reviewer">
        <Field
          label="Who is reviewing?"
          hint={
            !reviewers.length
              ? 'Add a memory with your name first; reviewers come from the family’s people.'
              : chosen
                ? 'Decisions are saved under this name.'
                : 'Choose your name to answer the questions below. The person the memories are about is not asked to review.'
          }
        >
          <select value={chosen ? reviewer : ''} onChange={(e) => chooseReviewer(e.target.value)}>
            <option value="">Choose a family member</option>
            {reviewers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.canonical_name}
                {p.relationship_to_focal ? ` (${p.relationship_to_focal})` : ''}
              </option>
            ))}
          </select>
        </Field>
      </Card>

      <Async result={queue} loadingLabel="Gathering things to review…" skeleton={{ variant: 'text', count: 3, lines: 3 }} emptyTitle="Nothing to review">
        {(data) => {
          const pendingFlags = flags.data || []
          const recent = data.recently_confirmed || []
          const total =
            data.unverified_facts.length +
            data.duplicate_candidates.length +
            data.conflicts.length +
            data.people_to_confirm.length +
            pendingFlags.length
          const recentSection = recent.length > 0 && (
            <Section
              id="review-recent"
              title="Recently confirmed"
              lede="Confirmed by mistake? The person who confirmed a detail can undo it, and it goes back to review."
            >
              {recent.map((f) => (
                <Card as="article" key={f.id} className="review__item" aria-labelledby={`recent-${f.id}`}>
                  <div className="review__badges">
                    <FactBadge kind="verified" />
                  </div>
                  <p className="review__memory">{f.event_title}</p>
                  <p id={`recent-${f.id}`} className="review__claim">
                    {FIELD_LABELS[f.field] || f.field}: <strong>{f.value}</strong> — confirmed by {nameOf(f.latest_review.reviewer_person_id)}
                  </p>
                  <Actions>{undoButton(f)}</Actions>
                </Card>
              ))}
            </Section>
          )
          if (total === 0)
            return (
              <>
                <Empty title="Nothing to review" icon="review">
                  Everything the models suggested has been looked at. New uploads may add more.
                </Empty>
                {recentSection}
              </>
            )
          return (
            <>
              {data.unverified_facts.length > 0 && (
                <Section
                  id="review-facts"
                  title="Details the models suggested"
                  lede="Confirm a detail only if you know it is right. Confirmed details become verified facts."
                >
                  {data.unverified_facts.map((f) => {
                    const past = f.latest_review && PAST[f.latest_review.decision]
                    return (
                      <Card as="article" key={f.id} className="review__item" aria-labelledby={`fact-${f.id}`}>
                        <div className="review__badges">
                          <FactBadge kind="unverified" />
                          <Badge>{SOURCE_BADGES[f.source] || f.source}</Badge>
                          {past && <Badge tone="neutral">{past}</Badge>}
                        </div>
                        <p className="review__memory">{f.event_title}</p>
                        <p id={`fact-${f.id}`} className="review__claim">
                          {SOURCE_PHRASES[f.source] || 'A model suggested'}
                          {FIELD_PHRASES[f.field] || ''}: <strong>{f.value}</strong>
                        </p>
                        <Actions>
                          {button(
                            `fact-${f.id}-confirm`,
                            'Confirm',
                            () => api.reviewFact(familyId, f.id, 'confirm', reviewer),
                            'Confirmed. It is now a verified fact. You can undo it under “Recently confirmed”.',
                            'primary',
                          )}
                          {button(
                            `fact-${f.id}-reject`,
                            'Not right',
                            () => api.reviewFact(familyId, f.id, 'reject', reviewer),
                            'Marked not right. It will not be used.',
                          )}
                          {button(
                            `fact-${f.id}-unsure`,
                            'Not sure',
                            () => api.reviewFact(familyId, f.id, 'unsure', reviewer),
                            'Saved as not sure.',
                            'quiet',
                          )}
                          {past && undoButton(f)}
                        </Actions>
                      </Card>
                    )
                  })}
                </Section>
              )}

              {data.duplicate_candidates.length > 0 && (
                <Section
                  id="review-pairs"
                  title="Might these be the same memory?"
                  lede="Two uploads look alike. Your answer helps the app link memories better; nothing is merged yet."
                >
                  {data.duplicate_candidates.map((c) => (
                    <Card as="article" key={c.id} className="review__item" aria-label={`${c.title_a} and ${c.title_b}`}>
                      <div className="review__pair">
                        <Side title={c.title_a} date={c.date_a} place={c.place_a} />
                        <Side title={c.title_b} date={c.date_b} place={c.place_b} />
                      </div>
                      <Actions>
                        {['same', 'different', 'unsure'].map((d) =>
                          button(
                            `pair-${c.id}-${d}`,
                            { same: 'Same memory', different: 'Different', unsure: 'Not sure' }[d],
                            () => api.decideDuplicate(familyId, c.id, d, chosen.canonical_name),
                            'Thanks, your answer is saved.',
                            d === 'unsure' ? 'quiet' : 'secondary',
                          ),
                        )}
                      </Actions>
                    </Card>
                  ))}
                </Section>
              )}

              {pendingFlags.length > 0 && (
                <Section
                  id="review-flags"
                  title="Photo and voice note checks"
                  lede="A quick check, not an error: the words and the photo matched less closely than usual. Most are fine."
                >
                  {pendingFlags.map((flag) => (
                    <Card as="article" key={flag.id} className="review__item review__flag" aria-labelledby={`flag-${flag.id}`}>
                      <figure className="print print--small">
                        <img src={mediaUrl(`/families/${familyId}/media/${flag.media_item_id}`)} alt="The uploaded photo" />
                      </figure>
                      <div>
                        <p className="review__memory">{flag.event_title || 'A recent upload'}</p>
                        <p id={`flag-${flag.id}`} className="review__claim">
                          This voice note may not be about this photo.
                        </p>
                        <Actions>
                          {button(
                            `flag-${flag.id}-ok`,
                            'Looks right',
                            () => api.decideMediaFlag(familyId, flag.id, 'ok'),
                            'Thanks, marked as right.',
                          )}
                          {button(
                            `flag-${flag.id}-wrong`,
                            'Wrong photo',
                            () => api.decideMediaFlag(familyId, flag.id, 'wrong'),
                            'Thanks. The voice note is no longer used for this memory.',
                          )}
                        </Actions>
                      </div>
                    </Card>
                  ))}
                </Section>
              )}

              {data.conflicts.length > 0 && (
                <Section
                  id="review-conflicts"
                  title="Where the family remembers differently"
                  lede="Both answers are kept. The app never picks one; talk it over if you like."
                >
                  {data.conflicts.map((c) => (
                    <Card as="article" key={c.conflict_group} className="review__item" aria-labelledby={`conflict-${c.conflict_group}`}>
                      <div className="review__badges">
                        <FactBadge kind="conflict" />
                      </div>
                      <p id={`conflict-${c.conflict_group}`} className="review__memory">
                        {c.event_title}: {(FIELD_LABELS[c.field] || c.field).toLowerCase()}
                      </p>
                      <ul className="review__values">
                        {c.facts.map((f) => (
                          <li key={f.id}>
                            <strong>{f.value}</strong> — {f.source_person_name || 'a family member'}
                          </li>
                        ))}
                      </ul>
                    </Card>
                  ))}
                </Section>
              )}

              {data.people_to_confirm.length > 0 && (
                <Section
                  id="review-people"
                  title="Who is this?"
                  lede="These names came up in uploads but did not match anyone the app knows."
                >
                  {data.people_to_confirm.map((p) => {
                    const into = known.find((k) => k.id === mergeInto[p.id])
                    return (
                      <Card as="article" key={p.id} className="review__item review__person" aria-labelledby={`person-${p.id}`}>
                        <p id={`person-${p.id}`} className="review__claim">
                          <strong>{p.canonical_name}</strong>
                        </p>
                        <Actions>
                          {button(
                            `person-${p.id}`,
                            'Yes, we know them',
                            () => api.confirmPerson(familyId, p.id),
                            `${p.canonical_name} is confirmed.`,
                          )}
                        </Actions>
                        {known.length > 0 && (
                          <>
                            <Field label="Or is this someone already listed?" hint="Their memories move to that person, and this name is kept as another name for them.">
                              <select value={into ? into.id : ''} onChange={(e) => setMergeInto({ ...mergeInto, [p.id]: e.target.value })}>
                                <option value="">Choose a person</option>
                                {known.map((k) => (
                                  <option key={k.id} value={k.id}>
                                    {k.canonical_name}
                                  </option>
                                ))}
                              </select>
                            </Field>
                            <Actions>
                              {into
                                ? button(
                                    `person-${p.id}-merge`,
                                    `Same person as ${into.canonical_name}`,
                                    () => api.mergePerson(familyId, p.id, into.id),
                                    `${p.canonical_name} is now another name for ${into.canonical_name}.`,
                                  )
                                : null}
                            </Actions>
                          </>
                        )}
                      </Card>
                    )
                  })}
                </Section>
              )}

              {recentSection}
            </>
          )
        }}
      </Async>
    </section>
  )
}
