import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { audioExtension, useObjectUrlRef } from './useObjectUrl.js'
import { VoiceRecorder } from './VoiceRecorder.jsx'

beforeEach(() => {
  let n = 0
  URL.createObjectURL = vi.fn(() => `blob:test/${++n}`)
  URL.revokeObjectURL = vi.fn()
})

afterEach(() => {
  delete URL.createObjectURL
  delete URL.revokeObjectURL
})

describe('audioExtension', () => {
  it.each([
    ['audio/webm;codecs=opus', 'webm'],
    ['audio/ogg; codecs=opus', 'ogg'],
    ['audio/mp4', 'm4a'],
    ['audio/aac', 'm4a'],
    ['audio/mpeg', 'mp3'],
    ['audio/x-wav', 'wav'],
    ['AUDIO/WEBM', 'webm'],
    ['video/quicktime', 'webm'],
    ['', 'webm'],
    [undefined, 'webm'],
  ])('%s -> %s', (type, ext) => {
    expect(audioExtension(type)).toBe(ext)
  })
})

function Preview({ blob }) {
  const ref = useObjectUrlRef(blob)
  return <img ref={ref} alt="preview" />
}

describe('useObjectUrlRef', () => {
  it('creates one URL per blob and revokes it when the blob changes or unmounts', () => {
    const a = new Blob(['a'])
    const b = new Blob(['b'])
    const { rerender, unmount } = render(<Preview blob={a} />)
    expect(screen.getByAltText('preview')).toHaveAttribute('src', 'blob:test/1')
    rerender(<Preview blob={a} />)
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1)

    rerender(<Preview blob={b} />)
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:test/1')
    expect(screen.getByAltText('preview')).toHaveAttribute('src', 'blob:test/2')

    unmount()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:test/2')
  })
})

class FakeRecorder {
  static last = null
  constructor(stream) {
    this.stream = stream
    this.state = 'inactive'
    this.mimeType = 'audio/mp4'
    FakeRecorder.last = this
  }
  start() {
    this.state = 'recording'
  }
  stop() {
    this.state = 'inactive'
    this.ondataavailable?.({ data: new Blob(['x']) })
    this.onstop?.()
  }
}

function Harness({ onAudio }) {
  const [audio, setAudio] = useState(null)
  return (
    <VoiceRecorder
      audio={audio}
      setAudio={(a) => {
        onAudio?.(a)
        setAudio(a)
      }}
    />
  )
}

describe('VoiceRecorder', () => {
  let track
  beforeEach(() => {
    track = { stop: vi.fn() }
    vi.stubGlobal('MediaRecorder', FakeRecorder)
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: vi.fn(async () => ({ getTracks: () => [track] })) },
    })
  })
  afterEach(() => {
    delete navigator.mediaDevices
  })

  it('records a note named from its MIME type, previews and removes it', async () => {
    const onAudio = vi.fn()
    render(<Harness onAudio={onAudio} />)
    await userEvent.click(screen.getByRole('button', { name: 'Record a voice note' }))
    await userEvent.click(screen.getByRole('button', { name: 'Stop recording' }))
    const file = onAudio.mock.calls[0][0]
    expect(file.name).toBe('voice-note.m4a')
    expect(file.type).toBe('audio/mp4')
    expect(track.stop).toHaveBeenCalled()
    expect(screen.getByLabelText('Your voice note')).toHaveAttribute('src', 'blob:test/1')
    expect(screen.getByRole('button', { name: 'Record again' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Remove' }))
    expect(screen.queryByLabelText('Your voice note')).not.toBeInTheDocument()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:test/1')
  })

  it('stops the microphone and drops the note when unmounted mid-recording', async () => {
    const onAudio = vi.fn()
    const { unmount } = render(<Harness onAudio={onAudio} />)
    await userEvent.click(screen.getByRole('button', { name: 'Record a voice note' }))
    const rec = FakeRecorder.last
    expect(rec.state).toBe('recording')
    unmount()
    expect(rec.state).toBe('inactive')
    expect(track.stop).toHaveBeenCalled()
    expect(onAudio).not.toHaveBeenCalled()
  })

  it('releases the microphone when unmounted while permission is pending', async () => {
    let grant
    navigator.mediaDevices.getUserMedia = vi.fn(() => new Promise((resolve) => (grant = resolve)))
    FakeRecorder.last = null
    const { unmount } = render(<Harness />)
    await userEvent.click(screen.getByRole('button', { name: 'Record a voice note' }))
    expect(screen.getByRole('button', { name: 'Record a voice note' })).toBeDisabled()
    unmount()
    await act(async () => grant({ getTracks: () => [track] }))
    expect(track.stop).toHaveBeenCalled()
    expect(FakeRecorder.last).toBeNull()
  })

  it('explains when the microphone is refused', async () => {
    navigator.mediaDevices.getUserMedia = vi.fn(async () => {
      throw new Error('denied')
    })
    render(<Harness />)
    await userEvent.click(screen.getByRole('button', { name: 'Record a voice note' }))
    expect(screen.getByText(/microphone is not available/)).toBeInTheDocument()
  })

  it('accepts a chosen audio file', async () => {
    const onAudio = vi.fn()
    render(<Harness onAudio={onAudio} />)
    const file = new File(['x'], 'note.mp3', { type: 'audio/mpeg' })
    await act(() => userEvent.upload(screen.getByLabelText(/choose an audio file/i), file))
    expect(onAudio).toHaveBeenCalledWith(file)
    expect(screen.getByRole('button', { name: 'Record instead' })).toBeInTheDocument() // nothing was recorded
  })

  it('offers only the file picker without MediaRecorder', () => {
    vi.stubGlobal('MediaRecorder', undefined)
    delete window.MediaRecorder
    render(<Harness />)
    expect(screen.queryByRole('button', { name: /Record/ })).not.toBeInTheDocument()
    expect(screen.getByLabelText('Choose an audio file')).toBeInTheDocument()
  })
})
