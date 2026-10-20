// Shared loading / error / empty states, used by every data view.

export function Loading({ label = 'Loading…' }) {
  return (
    <div className="state state--loading" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      {label}
    </div>
  )
}

export function ErrorState({ error, onRetry }) {
  return (
    <div className="state state--error" role="alert">
      <strong>Something went wrong.</strong>
      <span>{error?.message || String(error)}</span>
      {onRetry && (
        <button type="button" className="btn btn--quiet" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  )
}

export function Empty({ title, children }) {
  return (
    <div className="state state--empty">
      <strong>{title}</strong>
      {children && <span>{children}</span>}
    </div>
  )
}

// Render the right state for a useApi() result, or the children when data is ready.
export function Async({ result, empty, emptyTitle, loadingLabel, children }) {
  if (result.loading) return <Loading label={loadingLabel} />
  if (result.error) return <ErrorState error={result.error} onRetry={result.reload} />
  const isEmpty = Array.isArray(result.data) ? result.data.length === 0 : !result.data
  if (isEmpty) return <Empty title={emptyTitle}>{empty}</Empty>
  return children(result.data)
}
