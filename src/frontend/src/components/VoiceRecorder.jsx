import { useEffect, useRef, useState } from 'react'
import { Button } from './Button.jsx'
import { Icon } from './Icon.jsx'
import { audioExtension, useObjectUrlRef } from './useObjectUrl.js'

/**
 * Record a short voice note in the browser (falls back to choosing a file).
 * The file name's extension comes from the recorder's real MIME type, the preview URL is
 * revoked when it changes, and a recording in progress is stopped if the view goes away.
 */
export function VoiceRecorder({ audio, setAudio }) {
  const [recording, setRecording] = useState(false)
  const [error, setError] = useState(null)
  const recorder = useRef(null)
  const previewRef = useObjectUrlRef(audio)
  const supported = typeof window !== 'undefined' && 'MediaRecorder' in window && navigator.mediaDevices

  // Leaving the page mid-recording: release the microphone and drop the half-made note.
  useEffect(
    () => () => {
      const rec = recorder.current
      if (rec && rec.state !== 'inactive') {
        rec.onstop = () => rec.stream.getTracks().forEach((t) => t.stop())
        rec.stop()
      }
    },
    [],
  )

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
        setAudio(new File(chunks, `voice-note.${audioExtension(type)}`, { type }))
      }
      rec.start()
      recorder.current = rec
      setRecording(true)
    } catch {
      setError('The microphone is not available. You can choose an audio file instead.')
    }
  }

  function stop() {
    recorder.current?.stop()
    setRecording(false)
  }

  return (
    <div className="recorder">
      {supported && (
        <Button
          variant={recording ? 'danger' : 'secondary'}
          className={recording ? 'is-recording' : ''}
          icon={recording ? undefined : 'mic'}
          onClick={recording ? stop : start}
        >
          {recording && <span className="rec-dot" aria-hidden="true" />}
          {recording ? 'Stop recording' : audio ? 'Record again' : 'Record a voice note'}
        </Button>
      )}
      <label className="file-link">
        <Icon name="upload" size={20} />
        {supported ? 'Or choose an audio file' : 'Choose an audio file'}
        <input
          className="sr-only"
          type="file"
          accept=".mp3,.m4a,.wav,.webm,.ogg"
          onChange={(e) => setAudio(e.target.files[0] || null)}
        />
      </label>
      {error && <p className="field__error">{error}</p>}
      {audio && !recording && (
        <div className="recorder__preview">
          <audio controls ref={previewRef} aria-label="Your voice note" />
          <Button variant="quiet" onClick={() => setAudio(null)}>
            Remove
          </Button>
        </div>
      )}
    </div>
  )
}
