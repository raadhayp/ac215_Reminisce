import { vi } from 'vitest'

/**
 * Replace global fetch with a router: `routes` maps 'METHOD /path' (path without /api) to a
 * value, a function of the request returning one, or `{ status, body }` for an error reply.
 * A route set to `'pending'` never resolves (for loading states). Unknown routes return 404.
 * Returns the vi.fn so tests can inspect the calls.
 */
export function mockFetch(routes) {
  const fn = vi.fn((url, options = {}) => {
    const path = url.replace(/^\/api/, '').split('?')[0]
    const key = `${options.method || 'GET'} ${path}`
    if (!(key in routes)) return Promise.resolve(reply(404, { detail: `no mock for ${key}` }))
    let value = routes[key]
    if (typeof value === 'function') value = value(url, options)
    if (value === 'pending') return new Promise(() => {})
    if (value && value.status && value.body !== undefined) return Promise.resolve(reply(value.status, value.body))
    return Promise.resolve(reply(200, value))
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

function reply(status, body) {
  return { ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) }
}

export const FAMILIES = [
  { id: 'fam-a', name: 'The Test family', focal_person: 'Ada Test', memories: 2 },
  { id: 'fam-b', name: 'The Other family', focal_person: 'Ben Other', memories: 1 },
]

export const PEOPLE = [
  { id: 'p1', canonical_name: 'Ada Test', is_focal: true, relationship_to_focal: 'self', birth_year: 1950, aliases: [], needs_confirmation: false, memories: 2 },
  { id: 'p2', canonical_name: 'Cy Test', is_focal: false, relationship_to_focal: 'son', birth_year: null, aliases: ['Cyrus'], needs_confirmation: false, memories: 1 },
  { id: 'p3', canonical_name: 'Aunt Dee', is_focal: false, relationship_to_focal: null, aliases: [], needs_confirmation: true, memories: 1 },
]

export const MEMORY = {
  id: 'ev1',
  title: 'Picnic by the lake',
  summary: 'A summer picnic by the lake.',
  life_period: 'childhood',
  approx_date: '1958-07',
  place: 'Lake Town',
  people: [
    { id: 'p1', name: 'Ada', is_focal: true, needs_confirmation: false },
    { id: 'p3', name: 'Aunt Dee', is_focal: false, needs_confirmation: true },
  ],
  facts: {
    verified: [{ id: 'f1', field: 'place', value: 'Lake Town', source: 'family_upload', source_person: 'Cy Test' }],
    unverified: [{ id: 'f2', field: 'detail', value: 'a red blanket', source: 'vlm', source_person: null }],
    conflicts: [
      {
        conflict_group: 'g1',
        field: 'date',
        facts: [
          { id: 'f3', value: '1958', source_person: 'Cy Test' },
          { id: 'f4', value: '1959', source_person: null },
        ],
      },
    ],
  },
  media: [
    { id: 'm1', kind: 'photo', url: '/media/m1', caption: 'Picnic', uploader: 'Cy Test', setting: 'a lake shore', activities: ['eating'], mood: 'happy', approx_era: '1950s' },
    { id: 'm2', kind: 'audio', url: '/media/m2', uploader: 'Cy Test', transcript: 'We had sandwiches.', speech_rate_wpm: 120, pause_count: 2, max_pause_ms: 900, low_confidence: true },
  ],
}

export const RUN = {
  data_version: 'v-test',
  git_commit: 'abc1234',
  models: { transcribe: 't', vlm: 'v', embedding: 'e', mock_models: 'true' },
  counts: { photos: 3, audio: 1, failed: 1 },
}
