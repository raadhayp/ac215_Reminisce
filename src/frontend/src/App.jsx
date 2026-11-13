import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { useApi } from './useApi.js'
import { Async } from './components/States.jsx'
import Footer from './components/Footer.jsx'
import UploadTab from './tabs/UploadTab.jsx'
import GraphTab from './tabs/GraphTab.jsx'
import SearchTab from './tabs/SearchTab.jsx'
import SessionTab from './tabs/SessionTab.jsx'

const TABS = [
  { id: 'upload', label: 'Upload', note: 'share a memory' },
  { id: 'graph', label: 'Memory Graph', note: 'what we know' },
  { id: 'search', label: 'Search', note: 'find a memory' },
  { id: 'session', label: 'Session', note: 'model picks the memory' },
]

function readStored(key, fallback) {
  try {
    return localStorage.getItem(key) ?? fallback
  } catch {
    return fallback
  }
}

export default function App() {
  const loadFamilies = useCallback(() => api.families(), [])
  const families = useApi(loadFamilies)
  const [familyId, setFamilyId] = useState(() => readStored('reminisce.family', ''))
  const [tab, setTab] = useState(() => readStored('reminisce.tab', 'graph'))

  // Default to the first family once the list arrives (or if the stored one is gone).
  const ids = families.data?.map((f) => f.id) || []
  const activeFamily = ids.includes(familyId) ? familyId : ids[0] || ''

  useEffect(() => {
    try {
      localStorage.setItem('reminisce.family', activeFamily)
      localStorage.setItem('reminisce.tab', tab)
    } catch {
      /* storage unavailable: preferences just are not remembered */
    }
  }, [activeFamily, tab])

  const current = families.data?.find((f) => f.id === activeFamily)

  return (
    <div className="app">
      <header className="masthead">
        <div className="masthead__brand">
          <svg className="sprig" viewBox="0 0 40 40" aria-hidden="true">
            <path d="M20 36c0-11 3-18 12-23-2 9-5 14-12 17M20 36c0-8-3-14-10-17 1 7 4 11 10 13" />
          </svg>
          <div>
            <h1>Reminisce</h1>
            <p>Family memories, kept in the family&apos;s own words.</p>
          </div>
        </div>
        <div className="masthead__family">
          <Async result={families} loadingLabel="Loading families…" emptyTitle="No families yet" empty="Run `make run` to load the synthetic families.">
            {(list) => (
              <label className="family-picker">
                <span>Family</span>
                <select value={activeFamily} onChange={(e) => setFamilyId(e.target.value)}>
                  {list.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.name}
                    </option>
                  ))}
                </select>
                {current && (
                  <small>
                    remembering with <strong>{current.focal_person}</strong> · {current.memories} memories
                  </small>
                )}
              </label>
            )}
          </Async>
        </div>
      </header>

      <nav className="tabs" role="tablist" aria-label="Sections">
        {TABS.map((t, i) => (
          <button
            key={t.id}
            role="tab"
            id={`tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls="panel"
            className="tabs__tab"
            onClick={() => setTab(t.id)}
          >
            <span className="tabs__num">{String(i + 1).padStart(2, '0')}</span>
            {t.label}
            <span className="tabs__note">{t.note}</span>
          </button>
        ))}
      </nav>

      <main id="panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="panel-main">
        {activeFamily && (
          <div key={`${activeFamily}-${tab}`} className="fade-in">
            {tab === 'upload' && (
              <UploadTab
                familyId={activeFamily}
                onViewGraph={() => {
                  families.reload() // refresh the memory count in the header
                  setTab('graph')
                }}
              />
            )}
            {tab === 'graph' && <GraphTab familyId={activeFamily} />}
            {tab === 'search' && <SearchTab familyId={activeFamily} />}
            {tab === 'session' && <SessionTab familyId={activeFamily} />}
          </div>
        )}
      </main>
      <Footer />
    </div>
  )
}
