import { useRef, useState } from 'react'
import { api } from '../api.js'
import { Button } from '../components/Button.jsx'
import { Card } from '../components/Card.jsx'
import { PageHeader } from '../components/PageHeader.jsx'
import { Empty, ErrorState, Loading } from '../components/States.jsx'

const EXAMPLES = ['a wedding in the rain', 'cooking for the holidays', 'graduation day', 'a trip back home']

export default function SearchTab({ familyId }) {
  const [query, setQuery] = useState('')
  const [k, setK] = useState(5)
  const [state, setState] = useState({ status: 'idle' })
  const latest = useRef(0) // id of the newest search; older replies are ignored

  async function search(text) {
    const q = (text ?? query).trim()
    if (!q) return
    setQuery(q)
    setState({ status: 'loading' })
    const id = ++latest.current
    try {
      const data = await api.retrieve(familyId, q, k)
      if (id === latest.current) setState({ status: 'done', data })
    } catch (error) {
      if (id === latest.current) setState({ status: 'error', error })
    }
  }

  return (
    <section className="search" aria-label="Search memories">
      <PageHeader title="Search memories">
        Ask in plain words. Your question is compared with each of this family&apos;s memories, and the exact text that
        matched is shown with each result.
      </PageHeader>
      <form
        className="search__form"
        role="search"
        onSubmit={(e) => {
          e.preventDefault()
          search()
        }}
      >
        <label className="sr-only" htmlFor="q">
          Search query
        </label>
        <input
          id="q"
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="e.g. the day she became a citizen"
          maxLength={500}
        />
        <label className="search__k">
          <span>Results</span>
          <select value={k} onChange={(e) => setK(Number(e.target.value))}>
            {[3, 5, 10].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <Button
          variant="primary"
          icon="search"
          type="submit"
          disabled={!query.trim()}
          busy={state.status === 'loading'}
          busyLabel="Searching…"
        >
          Search
        </Button>
      </form>
      <div className="search__examples">
        <span>Try</span>
        {EXAMPLES.map((ex) => (
          <button key={ex} type="button" className="chip chip--button" onClick={() => search(ex)}>
            {ex}
          </button>
        ))}
      </div>

      {state.status === 'idle' && (
        <Empty title="Nothing searched yet" icon="search">
          Results appear here, closest match first.
        </Empty>
      )}
      {state.status === 'loading' && <Loading label="Searching…" skeleton={{ variant: 'text', count: 3, lines: 2 }} />}
      {state.status === 'error' && <ErrorState error={state.error} onRetry={() => search()} />}
      {state.status === 'done' &&
        (state.data.results.length === 0 ? (
          <Empty title="No memories found" icon="search">
            This family has no memories to search yet.
          </Empty>
        ) : (
          <ol className="results">
            {state.data.results.map((r, i) => (
              <Card as="li" key={r.event_id} className="result" style={{ '--i': i }}>
                <div className="result__head">
                  <span className="result__rank" aria-label={`Result ${i + 1}`}>
                    {i + 1}
                  </span>
                  <h3>{r.title}</h3>
                  <span className="result__score" title="Cosine similarity">
                    <span className="meter" style={{ '--v': Math.max(0, r.score) }} aria-hidden="true" />
                    <span className="sr-only">Similarity </span>
                    {r.score.toFixed(3)}
                  </span>
                </div>
                <details>
                  <summary>Retrieved chunk text</summary>
                  <pre>{r.chunk_text}</pre>
                </details>
              </Card>
            ))}
          </ol>
        ))}
      {state.status === 'done' && (
        <p className="fineprint">
          Embedding model: {state.data.embedding_model}. Family: {state.data.family_id}
        </p>
      )}
    </section>
  )
}
