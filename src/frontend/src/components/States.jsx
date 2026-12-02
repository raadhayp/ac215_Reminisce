// Shared loading / error / empty states, used by every data view.
import { Button } from './Button.jsx'
import { Icon } from './Icon.jsx'
import { Skeleton } from './Skeleton.jsx'

/**
 * Something is on its way. With `skeleton` (props for <Skeleton>) it shows placeholder
 * shapes; otherwise a spinner and the label. Either way the label is announced.
 */
export function Loading({ label = 'Loading…', skeleton }) {
  if (skeleton) {
    return (
      <div className="state state--skeleton" role="status" aria-live="polite">
        <span className="sr-only">{label}</span>
        <Skeleton {...skeleton} />
      </div>
    )
  }
  return (
    <div className="state state--loading" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      {label}
    </div>
  )
}

/** A request failed: say what happened and, with `onRetry`, offer to try again. */
export function ErrorState({ error, onRetry }) {
  return (
    <div className="state state--error" role="alert">
      <Icon name="alert" className="state__icon" />
      <div className="state__text">
        <strong>That did not work.</strong>
        <span>{error?.message || String(error)}</span>
      </div>
      {onRetry && (
        <Button variant="secondary" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}

/** Nothing to show yet: a title, a sentence on what to do next, and an optional `action` element. */
export function Empty({ title, icon = 'memories', action, children }) {
  return (
    <div className="state state--empty">
      <span className="state__mark" aria-hidden="true">
        <Icon name={icon} size={28} />
      </span>
      <strong>{title}</strong>
      {children && <span>{children}</span>}
      {action}
    </div>
  )
}

/** Placeholder for a view that is planned but not built yet. */
export function ComingSoon({ title, icon, children }) {
  return (
    <Empty title={`${title} is on its way`} icon={icon}>
      {children}
    </Empty>
  )
}

/**
 * Render the right state for a useApi() result, or `children(data)` when data is ready.
 * `skeleton` (optional) is passed to Loading to show placeholder shapes instead of a spinner.
 */
export function Async({ result, empty, emptyTitle, emptyIcon, loadingLabel, skeleton, children }) {
  if (result.loading) return <Loading label={loadingLabel} skeleton={skeleton} />
  if (result.error) return <ErrorState error={result.error} onRetry={result.reload} />
  const isEmpty = Array.isArray(result.data) ? result.data.length === 0 : !result.data
  if (isEmpty)
    return (
      <Empty title={emptyTitle} icon={emptyIcon}>
        {empty}
      </Empty>
    )
  return children(result.data)
}
