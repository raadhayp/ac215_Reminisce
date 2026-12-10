// Every backend call goes through here. The base is a relative path: in Docker, nginx
// proxies /api to the api-service, so the browser never needs to know a backend host.
const API_BASE = '/api'

async function request(path, options = {}) {
  let response
  try {
    response = await fetch(`${API_BASE}${path}`, options)
  } catch {
    throw new Error('Could not reach the server. Is the app running?')
  }
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = body?.detail
    const message = Array.isArray(detail)
      ? detail.map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join('; ')
      : detail || `Request failed (${response.status})`
    const error = new Error(message)
    error.status = response.status
    throw error
  }
  return body
}

const json = (body) => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export const api = {
  // Accounts: the session is an HttpOnly cookie the browser sends with every /api request.
  me: () => request('/auth/me'),
  login: (email, password) => request('/auth/login', json({ email, password })),
  signup: ({ email, password, display_name }) =>
    request('/auth/signup', json({ email, password, display_name })),
  logout: () => request('/auth/logout', { method: 'POST' }),
  createFamily: ({ name, focal_person }) => request('/families', json({ name, focal_person })),
  addMember: (familyId, email) => request(`/families/${familyId}/members`, json({ email })),
  families: () => request('/families'),
  people: (familyId) => request(`/families/${familyId}/people`),
  memories: (familyId) => request(`/families/${familyId}/memories`),
  memory: (familyId, eventId) => request(`/families/${familyId}/memories/${eventId}`),
  chat: (familyId, message, conversationId = null) =>
    request(`/families/${familyId}/chat`, json({ message, conversation_id: conversationId })),
  latestRun: () => request('/runs/latest'),
  retrieve: (familyId, query, k) => request('/retrieve', json({ family_id: familyId, query, k })),
  upload: (familyId, formData) =>
    request(`/families/${familyId}/uploads`, { method: 'POST', body: formData }),
  mediaStatus: (familyId, mediaId) => request(`/families/${familyId}/media/${mediaId}/status`),
  // mode: 'baseline' (fixed order and ladder) or 'adaptive' (recall model + policy)
  nextCue: (familyId, mode = 'baseline', sessionId = null) =>
    request(`/families/${familyId}/${mode}/next-cue${sessionId ? `?session_id=${sessionId}` : ''}`),
  startSession: (familyId, kind = 'baseline') => request(`/families/${familyId}/sessions`, json({ kind })),
  recordAttempt: (familyId, sessionId, attempt) =>
    request(`/families/${familyId}/sessions/${sessionId}/attempts`, json(attempt)),
  review: (familyId) => request(`/families/${familyId}/review`),
  reviewFact: (familyId, factId, decision, reviewerPersonId) =>
    request(
      `/families/${familyId}/facts/${factId}/review`,
      json({ decision, reviewer_person_id: reviewerPersonId }),
    ),
  undoReview: (familyId, factId, reviewerPersonId) =>
    request(`/families/${familyId}/facts/${factId}/review/undo`, json({ reviewer_person_id: reviewerPersonId })),
  confirmPerson: (familyId, personId) =>
    request(`/families/${familyId}/people/${personId}/confirm`, { method: 'POST' }),
  mergePerson: (familyId, personId, intoPersonId) =>
    request(`/families/${familyId}/people/${personId}/merge`, json({ into_person_id: intoPersonId })),
  decideDuplicate: (familyId, candidateId, decision, decidedBy) =>
    request(
      `/families/${familyId}/duplicate-candidates/${candidateId}/decision`,
      json({ decision, decided_by: decidedBy }),
    ),
  mediaFlags: (familyId) => request(`/families/${familyId}/media-flags?status=pending`),
  decideMediaFlag: (familyId, flagId, decision) =>
    request(`/families/${familyId}/media-flags/${flagId}/decision`, json({ decision })),
  // keepalive lets the request finish while the page is being closed.
  endSession: (familyId, sessionId, { reason = 'completed', keepalive = false } = {}) =>
    request(`/families/${familyId}/sessions/${sessionId}/end`, { ...json({ stop_reason: reason }), keepalive }),
  progress: (familyId) => request(`/families/${familyId}/progress`),
  memoryHistory: (familyId, eventId) => request(`/families/${familyId}/memories/${eventId}/history`),
  schedule: (familyId) => request(`/families/${familyId}/schedule`),
  // The browser's time zone, so the suggested date is the family member's local date.
  suggestedSession: (familyId) =>
    request(
      `/families/${familyId}/schedule/suggested?tz=${encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone)}`,
    ),
  addSchedule: (familyId, plan) => request(`/families/${familyId}/schedule`, json(plan)),
  updateSchedule: (familyId, scheduleId, change) =>
    request(`/families/${familyId}/schedule/${scheduleId}`, { ...json(change), method: 'PATCH' }),
}

// Media URLs come from the API without the /api prefix.
export const mediaUrl = (path) => (path ? `${API_BASE}${path}` : null)
