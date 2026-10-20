import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { ErrorState } from '../components/States.jsx'

const POLL_MS = 1500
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

// Record a short voice note in the browser (falls back to choosing a file).
function VoiceRecorder({ audio, setAudio }) {
  const [recording, setRecording] = useState(false)
  const [error, setError] = useState(null)
  const recorder = useRef(null)
  const supported = typeof window !== 'undefined' && 'MediaRecorder' in window && navigator.mediaDevices
  const preview = audio ? URL.createObjectURL(audio) : null

  useEffect(() => () => preview && URL.revokeObjectURL(preview), [preview])

  async function start() {
    setError(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const chunks = []
      const rec = new MediaRecorder(stream)
      rec.ondataavailable = (e) => chunks.push(e.data)
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop())
        const type = rec.mimeType || 'audio/webm'
        setAudio(new File(chunks, `voice-note.${type.includes('mp4') ? 'm4a' : 'webm'}`, { type }))
      }
      rec.start()
      recorder.current = rec
      setRecording(true)
    } catch {
      setError('Microphone not available. You can choose an audio file instead.')
    }
  }

  function stop() {
    recorder.current?.stop()
    setRecording(false)
  }

  return (
    <div className="recorder">
      {supported && (
        <button
          type="button"
          className={`btn btn--record ${recording ? 'is-recording' : ''}`}
          onClick={recording ? stop : start}
        >
          <span className="dot" aria-hidden="true" />
          {recording ? 'Stop recording' : audio ? 'Record again' : 'Record a voice note'}
        </button>
      )}
      <label className="file-link">
        or choose an audio file
        <input type="file" accept=".mp3,.m4a,.wav,.webm,.ogg" onChange={(e) => setAudio(e.target.files[0] || null)} />
      </label>
      {error && <p className="field-error">{error}</p>}
      {audio && !recording && (
        <div className="recorder__preview">
          <audio controls src={preview} />
          <button type="button" className="btn btn--quiet" onClick={() => setAudio(null)}>
            Remove
          </button>
        </div>
      )}
    </div>
  )
}

function ProcessingStatus({ familyId, mediaId, onDone }) {
  const [status, setStatus] = useState({ status: 'processing' })

  useEffect(() => {
    let timer
    let stopped = false
    async function poll() {
      try {
        const s = await api.mediaStatus(familyId, mediaId)
        if (stopped) return
        setStatus(s)
        if (s.status === 'done' || s.status === 'failed') return
      } catch (error) {
        if (!stopped) setStatus({ status: 'failed', error: error.message })
        return
      }
      timer = setTimeout(poll, POLL_MS)
    }
    poll()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [familyId, mediaId])

  const steps = ['Saved', 'Transcribing & describing', 'Linking to the family graph', 'Done']
  const reached = status.status === 'done' ? 3 : status.status === 'failed' ? 0 : 1
  return (
    <div className={`status status--${status.status}`} role="status" aria-live="polite">
      <ol className="status__steps">
        {steps.map((s, i) => (
          <li key={s} className={i <= reached ? 'is-reached' : ''}>
            {s}
          </li>
        ))}
      </ol>
      {status.status === 'done' && (
        <p>
          Memory added.{' '}
          <button type="button" className="link" onClick={onDone}>
            See it in the memory graph →
          </button>
        </p>
      )}
      {status.status === 'pending' && (
        <p>Saved. Processing will start as soon as the processor is available — nothing is lost.</p>
      )}
      {status.status === 'failed' && <p className="field-error">Processing failed: {status.error}</p>}
    </div>
  )
}

export default function UploadTab({ familyId, onViewGraph }) {
  const loadPeople = useCallback(() => api.people(familyId), [familyId])
  const people = useApi(loadPeople)
  const [form, setForm] = useState(EMPTY_FORM)
  const [photo, setPhoto] = useState(null)
  const [audio, setAudio] = useState(null)
  const [submit, setSubmit] = useState({ status: 'idle' })
  const photoPreview = photo ? URL.createObjectURL(photo) : null

  useEffect(() => () => photoPreview && URL.revokeObjectURL(photoPreview), [photoPreview])

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })
  const knownPeople = people.data || []

  async function onSubmit(e) {
    e.preventDefault()
    const data = new FormData()
    Object.entries(form).forEach(([key, value]) => value !== '' && data.append(key, value))
    data.append('photo', photo)
    if (audio) data.append('audio', audio)
    setSubmit({ status: 'sending' })
    try {
      const result = await api.upload(familyId, data)
      setSubmit({ status: 'sent', result })
    } catch (error) {
      setSubmit({ status: 'error', error })
    }
  }

  function reset() {
    setForm(EMPTY_FORM)
    setPhoto(null)
    setAudio(null)
    setSubmit({ status: 'idle' })
  }

  if (submit.status === 'sent') {
    return (
      <section className="upload upload--sent">
        <div className="section-head">
          <h2>Thank you for sharing this memory</h2>
          <p>
            {submit.result.duplicate
              ? 'This photo was already uploaded for this family, so we kept the original.'
              : 'Your notes are stored exactly as you wrote them. Model suggestions are kept separate and marked unverified.'}
          </p>
        </div>
        <ProcessingStatus familyId={familyId} mediaId={submit.result.media_item_id} onDone={onViewGraph} />
        <button type="button" className="btn btn--quiet" onClick={reset}>
          Share another memory
        </button>
      </section>
    )
  }

  return (
    <section className="upload" aria-label="Share a memory">
      <div className="section-head">
        <h2>Share a memory</h2>
        <p>A photo and a few sentences in your own words are enough. Only what you write here is treated as fact.</p>
      </div>
      <form className="upload__form" onSubmit={onSubmit}>
        <div className="upload__photo">
          <label className={`dropzone ${photo ? 'has-photo' : ''}`}>
            {photo ? (
              <figure className="print print--large">
                <img src={photoPreview} alt="Selected photo preview" />
              </figure>
            ) : (
              <span className="dropzone__prompt">
                <strong>Choose a photo</strong>
                JPG, PNG or WebP, up to 15 MB
              </span>
            )}
            <input
              type="file"
              accept=".jpg,.jpeg,.png,.webp"
              required
              onChange={(e) => setPhoto(e.target.files[0] || null)}
              aria-label="Photo"
            />
          </label>
          <fieldset className="field">
            <legend>Voice note (optional)</legend>
            <VoiceRecorder audio={audio} setAudio={setAudio} />
          </fieldset>
        </div>

        <div className="upload__fields">
          <div className="row">
            <label className="field">
              Your name
              <input required list="family-people" value={form.uploader_name} onChange={set('uploader_name')} />
              <datalist id="family-people">
                {knownPeople.map((p) => (
                  <option key={p.id} value={p.canonical_name} />
                ))}
              </datalist>
            </label>
            <label className="field">
              Relationship
              <input
                value={form.uploader_relationship}
                onChange={set('uploader_relationship')}
                placeholder="e.g. daughter"
              />
            </label>
          </div>
          <label className="field">
            What is this memory? Tell it in your own words.
            <textarea
              required
              rows={6}
              maxLength={5000}
              value={form.notes}
              onChange={set('notes')}
              placeholder="Who was there, where it was, what happened, why it matters…"
            />
          </label>
          <label className="field">
            A short caption <span className="optional">optional</span>
            <input value={form.caption} onChange={set('caption')} maxLength={200} />
          </label>
          <div className="row">
            <label className="field">
              Roughly when <span className="optional">YYYY, YYYY-MM or 1970s</span>
              <input
                value={form.approx_date}
                onChange={set('approx_date')}
                pattern="\d{4}(s|-\d{2}|-\d{2}-\d{2})?"
                placeholder="1985-06"
              />
            </label>
            <label className="field">
              Where <span className="optional">optional</span>
              <input value={form.place} onChange={set('place')} placeholder="Duluth, MN" />
            </label>
          </div>
          <label className="field">
            Who is in it <span className="optional">names, separated by commas</span>
            <input value={form.people} onChange={set('people')} placeholder="Helen, Grandpa Walt" />
          </label>
          <fieldset className="field weight">
            <legend>How much does this memory mean to the family?</legend>
            {[1, 2, 3, 4, 5].map((n) => (
              <label key={n} className="weight__option">
                <input
                  type="radio"
                  name="weight"
                  value={n}
                  checked={form.emotional_weight === String(n)}
                  onChange={set('emotional_weight')}
                />
                <span>{n}</span>
              </label>
            ))}
          </fieldset>
          {submit.status === 'error' && <ErrorState error={submit.error} />}
          <button className="btn btn--primary" type="submit" disabled={!photo || submit.status === 'sending'}>
            {submit.status === 'sending' ? 'Saving…' : 'Add to the family memories'}
          </button>
        </div>
      </form>
    </section>
  )
}
