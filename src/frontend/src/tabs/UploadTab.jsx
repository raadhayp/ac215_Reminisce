import { useCallback, useEffect, useId, useState } from 'react'
import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { Button } from '../components/Button.jsx'
import { Card } from '../components/Card.jsx'
import { Field } from '../components/Field.jsx'
import { Icon } from '../components/Icon.jsx'
import { PageHeader } from '../components/PageHeader.jsx'
import { SegmentedControl } from '../components/SegmentedControl.jsx'
import { ErrorState } from '../components/States.jsx'
import { VoiceRecorder } from '../components/VoiceRecorder.jsx'
import { useObjectUrlRef } from '../components/useObjectUrl.js'

const POLL_MS = 1500
// Stop polling after this long; the family can then check again by hand.
export const POLL_LIMIT_MS = 3 * 60 * 1000
const EMPTY_FORM = {
  uploader_name: '',
  uploader_relationship: '',
  caption: '',
  notes: '',
  approx_date: '',
  place: '',
  people: '',
  emotional_weight: '',
}
const NO_CONSENT = { store: false, external: false }
const WEIGHTS = [1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: String(n) }))

function ProcessingStatus({ familyId, mediaId, onDone }) {
  const [status, setStatus] = useState({ status: 'processing' })
  const [round, setRound] = useState(0) // "Check again" bumps this to restart polling

  useEffect(() => {
    let timer
    let stopped = false
    const deadline = Date.now() + POLL_LIMIT_MS
    async function poll() {
      try {
        const s = await api.mediaStatus(familyId, mediaId)
        if (stopped) return
        setStatus(s)
        if (s.status === 'done' || s.status === 'failed') return
      } catch {
        // A network blip is not a processing failure: offer "Check again" instead.
        if (!stopped) setStatus({ status: 'slow' })
        return
      }
      if (Date.now() >= deadline) setStatus({ status: 'slow' })
      else timer = setTimeout(poll, POLL_MS)
    }
    poll()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [familyId, mediaId, round])

  const steps = ['Saved', 'Transcribing and describing', 'Linking to the family memories', 'Done']
  const reached = status.status === 'done' ? 3 : status.status === 'failed' ? 0 : 1
  return (
    <div className={`status status--${status.status}`} role="status" aria-live="polite">
      <ol className="status__steps">
        {steps.map((s, i) => (
          <li key={s} className={i <= reached ? 'is-reached' : ''} aria-current={i === reached ? 'step' : undefined}>
            <span className="status__dot" aria-hidden="true">
              {i <= reached && <Icon name="check" size={16} />}
            </span>
            {s}
          </li>
        ))}
      </ol>
      {status.status === 'done' && (
        <p className="status__note">
          Memory added.{' '}
          <button type="button" className="link" onClick={onDone}>
            See it in Memories
          </button>
        </p>
      )}
      {status.status === 'pending' && (
        <p className="status__note">Saved. Processing starts as soon as the processor is available, and nothing is lost.</p>
      )}
      {status.status === 'slow' && (
        <p className="status__note">
          Processing is taking longer than usual. Your memory is saved and nothing is lost.{' '}
          <button type="button" className="link" onClick={() => setRound((n) => n + 1)}>
            Check again
          </button>
        </p>
      )}
      {status.status === 'failed' && <p className="field__error">Processing failed: {status.error}</p>}
    </div>
  )
}

function PhotoPicker({ photo, setPhoto }) {
  const previewRef = useObjectUrlRef(photo)
  return (
    <label className={`dropzone ${photo ? 'has-photo' : ''}`}>
      {photo ? (
        <figure className="print print--large">
          <img ref={previewRef} alt="Selected photo preview" />
        </figure>
      ) : (
        <span className="dropzone__prompt">
          <Icon name="photo" size={32} />
          <strong>Choose a photo</strong>
          <span>JPG, PNG or WebP, up to 15 MB</span>
        </span>
      )}
      {photo && <span className="dropzone__change">Choose a different photo</span>}
      <input
        type="file"
        accept=".jpg,.jpeg,.png,.webp"
        required
        onChange={(e) => setPhoto(e.target.files[0] || null)}
        aria-label="Photo"
      />
    </label>
  )
}

export default function UploadTab({ familyId, onViewGraph }) {
  const loadPeople = useCallback(() => api.people(familyId), [familyId])
  const people = useApi(loadPeople)
  const [form, setForm] = useState(EMPTY_FORM)
  const [photo, setPhoto] = useState(null)
  const [audio, setAudio] = useState(null)
  const [submit, setSubmit] = useState({ status: 'idle' })
  const [consent, setConsent] = useState(NO_CONSENT)
  const consentId = useId()

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })
  const knownPeople = people.data || []

  async function onSubmit(e) {
    e.preventDefault()
    const data = new FormData()
    Object.entries(form).forEach(([key, value]) => value !== '' && data.append(key, value))
    data.append('photo', photo)
    if (audio) data.append('audio', audio)
    data.append('consent_store', String(consent.store))
    data.append('consent_external_models', String(consent.external))
    setSubmit({ status: 'sending' })
    try {
      const result = await api.upload(familyId, data)
      setSubmit({ status: 'sent', result })
    } catch (error) {
      const noConsent = error.status === 400 && /consent/i.test(error.message)
      const message =
        'Nothing was saved: please tick “Keep and use this memory in Reminisce” to give your permission.'
      setSubmit({ status: 'error', error: noConsent ? new Error(message) : error })
    }
  }

  function reset() {
    setForm(EMPTY_FORM)
    setPhoto(null)
    setAudio(null)
    setConsent(NO_CONSENT)
    setSubmit({ status: 'idle' })
  }

  if (submit.status === 'sent') {
    return (
      <section className="upload upload--sent" aria-label="Memory shared">
        <PageHeader title="Thank you for sharing this memory">
          {submit.result.duplicate
            ? 'This photo was already uploaded for this family, so we kept the original.'
            : 'Your notes are stored exactly as you wrote them. Model suggestions are kept separate and marked unverified.'}
        </PageHeader>
        <Card>
          <ProcessingStatus familyId={familyId} mediaId={submit.result.media_item_id} onDone={onViewGraph} />
        </Card>
        <Button variant="secondary" icon="upload" onClick={reset}>
          Share another memory
        </Button>
      </section>
    )
  }

  return (
    <section className="upload" aria-label="Share a memory">
      <PageHeader title="Share a memory">
        A photo and a few sentences in your own words are enough. Only what you write here is treated as fact.
      </PageHeader>
      <form className="upload__form" onSubmit={onSubmit}>
        <div className="upload__media">
          <PhotoPicker photo={photo} setPhoto={setPhoto} />
          <fieldset className="fieldset">
            <legend className="field__label">
              Voice note <span className="field__optional">(optional)</span>
            </legend>
            <VoiceRecorder audio={audio} setAudio={setAudio} />
          </fieldset>
        </div>

        <Card className="upload__fields">
          <div className="row">
            <Field label="Your name">
              <input required list="family-people" autoComplete="name" value={form.uploader_name} onChange={set('uploader_name')} />
            </Field>
            <datalist id="family-people">
              {knownPeople.map((p) => (
                <option key={p.id} value={p.canonical_name} />
              ))}
            </datalist>
            <Field label="Relationship" hint="To the person you are remembering with, e.g. daughter">
              <input value={form.uploader_relationship} onChange={set('uploader_relationship')} />
            </Field>
          </div>
          <Field label="What is this memory?" hint="Tell it in your own words: who was there, where, what happened, why it matters.">
            <textarea required rows={6} maxLength={5000} value={form.notes} onChange={set('notes')} />
          </Field>
          <Field label="A short caption" optional>
            <input value={form.caption} onChange={set('caption')} maxLength={200} />
          </Field>
          <div className="row">
            <Field label="Roughly when" optional hint="A year, year and month, or decade: 1985, 1985-06 or 1970s">
              <input
                value={form.approx_date}
                onChange={set('approx_date')}
                pattern="\d{4}(s|-\d{2}|-\d{2}-\d{2})?"
                title="A year, year and month, or decade, like 1985, 1985-06 or 1970s"
                inputMode="numeric"
              />
            </Field>
            <Field label="Where" optional hint="A town or a place, e.g. Duluth, MN">
              <input value={form.place} onChange={set('place')} />
            </Field>
          </div>
          <Field label="Who is in it" optional hint="Names, separated by commas">
            <input value={form.people} onChange={set('people')} />
          </Field>
          <SegmentedControl
            legend="How much does this memory mean to the family? (1 a little, 5 a great deal)"
            name="weight"
            options={WEIGHTS}
            value={form.emotional_weight}
            onChange={(v) => setForm({ ...form, emotional_weight: v })}
          />
          <fieldset className="fieldset consent">
            <legend className="field__label">Your permission</legend>
            <div className="consent__option">
              <input
                id={`${consentId}-store-box`}
                type="checkbox"
                required
                checked={consent.store}
                aria-describedby={`${consentId}-store`}
                onChange={(e) => setConsent({ ...consent, store: e.target.checked })}
              />
              <span className="consent__text">
                <label htmlFor={`${consentId}-store-box`}>Keep and use this memory in Reminisce</label>
                <span id={`${consentId}-store`}>
                  Required. The photo, voice note and your words are stored for this family only and used to build its
                  memories and practice sessions. Location data is removed from the photo.
                </span>
              </span>
            </div>
            <div className="consent__option">
              <input
                id={`${consentId}-external-box`}
                type="checkbox"
                checked={consent.external}
                aria-describedby={`${consentId}-external`}
                onChange={(e) => setConsent({ ...consent, external: e.target.checked })}
              />
              <span className="consent__text">
                <label htmlFor={`${consentId}-external-box`}>Also allow outside AI services (OpenAI)</label>
                <span id={`${consentId}-external`}>
                  Optional. Lets the app send this photo and voice note to OpenAI to describe the photo and write out the
                  voice note. If you leave this off, nothing is sent outside and the app uses simpler built-in steps.
                </span>
              </span>
            </div>
          </fieldset>
          {submit.status === 'error' && <ErrorState error={submit.error} />}
          <Button
            variant="primary"
            size="lg"
            type="submit"
            disabled={!photo || !consent.store}
            busy={submit.status === 'sending'}
            busyLabel="Saving…"
          >
            Add to the family memories
          </Button>
          {!photo && <p className="field__hint">Choose a photo first.</p>}
          {photo && !consent.store && (
            <p className="field__hint">Tick “Keep and use this memory” to add it.</p>
          )}
        </Card>
      </form>
    </section>
  )
}
