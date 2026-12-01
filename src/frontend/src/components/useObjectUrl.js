import { useCallback } from 'react'

/**
 * Show a local File/Blob in an <img> or <audio> without leaking memory.
 * Returns a callback ref: the object URL is created once per blob when the element mounts
 * and revoked when the blob changes or the element unmounts (React 19 ref cleanup).
 * Usage: `<img ref={useObjectUrlRef(photo)} alt="…" />`.
 */
export function useObjectUrlRef(blob) {
  return useCallback(
    (node) => {
      if (!node || !blob) return undefined
      const url = URL.createObjectURL(blob)
      node.src = url
      return () => URL.revokeObjectURL(url)
    },
    [blob],
  )
}

const AUDIO_EXTENSIONS = {
  'audio/webm': 'webm',
  'audio/ogg': 'ogg',
  'audio/mp4': 'm4a',
  'audio/x-m4a': 'm4a',
  'audio/aac': 'm4a',
  'audio/mpeg': 'mp3',
  'audio/wav': 'wav',
  'audio/x-wav': 'wav',
}

/**
 * File extension for a recorded audio MIME type, e.g. 'audio/webm;codecs=opus' -> 'webm'.
 * Only types the API accepts are mapped; anything else falls back to webm (Chrome's default).
 */
export function audioExtension(mimeType = '') {
  return AUDIO_EXTENSIONS[mimeType.split(';')[0].trim().toLowerCase()] || 'webm'
}
