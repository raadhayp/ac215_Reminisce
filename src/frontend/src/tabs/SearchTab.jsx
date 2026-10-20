import { useState } from 'react'
import { api } from '../api.js'
import { Empty, ErrorState, Loading } from '../components/States.jsx'

const EXAMPLES = ['a wedding in the rain', 'cooking for the holidays', 'graduation day', 'a trip back home']

export default function SearchTab({ familyId }) {
  const [query, setQuery] = useState('')
  const [k, setK] = useState(5)
  const [state, setState] = useState({ status: 'idle' })

  async function search(text) {
    const q = (text ?? query).trim()
    if (!q) return
    setQuery(q)
    setState({ status: 'loading' })
    try {
      const data = await api.retrieve(familyId, q, k)
      setState({ status: 'done', data })
    } catch (error) {
      setState({ status: 'error', error })
    }
  }

  return (
    <section className="search" aria-label="Search memories">
      <div className="section-head">
        <h2>Search memories</h2>
        <p>
          Ask in plain words. Your question is embedded and compared with each memory&apos;s chunk, only within this
          family. The exact retrieved text is shown below.
        </p>
      </div>
      <form
        className="search__form"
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
          top
          <select value={k} onChange={(e) => setK(Number(e.target.value))}>
            {[3, 5, 10].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <button className="btn" type="submit" disabled={!query.trim() || state.status === 'loading'}>
          Search
        </button>
      </form>
      <div className="search__examples">
        Try:{' '}
        {EXAMPLES.map((ex) => (
          <button key={ex} type="button" className="chip chip--button" onClick={() => search(ex)}>
            {ex}
          </button>
        ))}
      </div>

      {state.status === 'idle' && <Empty title="Nothing searched yet">Results appear here with their scores.</Empty>}
      {state.status === 'loading' && <Loading label="Searching…" />}
      {state.status === 'error' && <ErrorState error={state.error} onRetry={() => search()} />}
      {state.status === 'done' &&
        (state.data.results.length === 0 ? (
          <Empty title="No memories found">This family has no memories to search yet.</Empty>
        ) : (
          <ol className="results">
            {state.data.results.map((r, i) => (
              <li key={r.event_id} className="result" style={{ '--i': i }}>
                <div className="result__head">
                  <span className="result__rank">{i + 1}</span>
                  <h3>{r.title}</h3>
                  <span className="result__score" title="Cosine similarity">
                    <span className="meter" style={{ '--v': Math.max(0, r.score) }} aria-hidden="true" />
                    {r.score.toFixed(3)}
                  </span>
                </div>
                <details>
                  <summary>Retrieved chunk text</summary>
                  <pre>{r.chunk_text}</pre>
                </details>
              </li>
            ))}
          </ol>
        ))}
      {state.status === 'done' && (
        <p className="fineprint">
          Embedding model: {state.data.embedding_model} · family: {state.data.family_id}
        </p>
      )}
    </section>
  )
}
