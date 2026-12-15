import { useCallback } from 'react'
import { api } from '../api.js'
import { useApi } from '../useApi.js'

// Provenance footer: which data version and models produced what you are looking at.
export default function Footer() {
  const load = useCallback(() => api.latestRun(), [])
  const run = useApi(load)
  const r = run.data
  return (
    <footer className="footer">
      {run.loading && <span>Loading pipeline info…</span>}
      {run.error && <span>Pipeline info unavailable ({run.error.message})</span>}
      {r && (
        <dl className="footer__facts">
          <div>
            <dt>Data version</dt>
            <dd>
              <code>{r.data_version}</code>
            </dd>
          </div>
          <div>
            <dt>Code</dt>
            <dd>
              <code>{r.git_commit}</code>
            </dd>
          </div>
          <div>
            <dt>Models</dt>
            <dd>
              {r.models.transcribe} · {r.models.vlm} · {r.models.embedding}
              {r.models.mock_models === 'true' && (
                <span className="tag">Demo mode: photos and voice notes use recorded AI responses</span>
              )}
            </dd>
          </div>
          <div>
            <dt>Last ingest</dt>
            <dd>
              {r.counts.photos ?? 0} photos, {r.counts.audio ?? 0} voice notes
              {r.counts.failed ? `, ${r.counts.failed} failed` : ''}
            </dd>
          </div>
        </dl>
      )}
      <p className="footer__note">
        Reminisce is a family memory companion. It is not a medical device and makes no diagnosis.
      </p>
    </footer>
  )
}
