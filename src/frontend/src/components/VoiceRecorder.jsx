import { useEffect, useRef, useState } from 'react'

// Record a short voice note in the browser (falls back to choosing a file).
export function VoiceRecorder({ audio, setAudio }) {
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
