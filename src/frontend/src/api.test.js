// The API client's error mapping: every failure reaches the UI as an Error with a readable
// message (and the HTTP status, so callers can treat 404/409 as "empty").
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, mediaUrl } from './api.js'

function respond(status, body) {
  return vi.fn().mockResolvedValue({
    ok: status < 400,
    status,
    json: () => (body === undefined ? Promise.reject(new Error('no body')) : Promise.resolve(body)),
  })
}

afterEach(() => vi.unstubAllGlobals())

describe('api request', () => {
  it('returns the JSON body and calls the /api-prefixed path', async () => {
    const fetch = respond(200, [{ id: 'fam-russo' }])
    vi.stubGlobal('fetch', fetch)
    await expect(api.families()).resolves.toEqual([{ id: 'fam-russo' }])
    expect(fetch.mock.calls[0][0]).toBe('/api/families')
  })

  it('posts JSON for retrieval', async () => {
    const fetch = respond(200, { results: [] })
    vi.stubGlobal('fetch', fetch)
    await api.retrieve('fam-russo', 'a wedding', 3)
    const [, options] = fetch.mock.calls[0]
    expect(options.method).toBe('POST')
    expect(JSON.parse(options.body)).toEqual({ family_id: 'fam-russo', query: 'a wedding', k: 3 })
  })

  it('uses the server detail and keeps the status', async () => {
    vi.stubGlobal('fetch', respond(404, { detail: 'family not found' }))
    await expect(api.people('fam-x')).rejects.toMatchObject({ message: 'family not found', status: 404 })
  })

  it('joins FastAPI validation errors field by field', async () => {
    const detail = [
      { loc: ['body', 'notes'], msg: 'Field required' },
      { loc: ['body', 'uploader_name'], msg: 'Field required' },
    ]
    vi.stubGlobal('fetch', respond(422, { detail }))
    await expect(api.upload('fam-russo', new FormData())).rejects.toThrow(
      'notes: Field required; uploader_name: Field required',
    )
  })

  it('falls back to the status when the body is not JSON', async () => {
    vi.stubGlobal('fetch', respond(502))
    await expect(api.latestRun()).rejects.toMatchObject({ message: 'Request failed (502)', status: 502 })
  })

  it('explains a network failure', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(api.families()).rejects.toThrow('Could not reach the server')
  })

  it('builds the adaptive next-cue path with the session id', async () => {
    const fetch = respond(200, {})
    vi.stubGlobal('fetch', fetch)
    await api.nextCue('fam-russo', 'adaptive', 's1')
    expect(fetch.mock.calls[0][0]).toBe('/api/families/fam-russo/adaptive/next-cue?session_id=s1')
  })

  it('sends the browser time zone for the suggested date', async () => {
    const fetch = respond(200, {})
    vi.stubGlobal('fetch', fetch)
    const zone = vi.spyOn(Intl.DateTimeFormat.prototype, 'resolvedOptions').mockReturnValue({ timeZone: 'America/New_York' })
    await api.suggestedSession('fam-russo')
    zone.mockRestore()
    expect(fetch.mock.calls[0][0]).toBe('/api/families/fam-russo/schedule/suggested?tz=America%2FNew_York')
  })

  it('builds the baseline next-cue path with the session id', async () => {
    const fetch = respond(200, {})
    vi.stubGlobal('fetch', fetch)
    await api.nextCue('fam-russo', 'baseline', 's1')
    expect(fetch.mock.calls[0][0]).toBe('/api/families/fam-russo/baseline/next-cue?session_id=s1')
  })
})

describe('mediaUrl', () => {
  it('prefixes API paths and passes null through', () => {
    expect(mediaUrl('/families/f/media/m')).toBe('/api/families/f/media/m')
    expect(mediaUrl(null)).toBeNull()
  })
})
