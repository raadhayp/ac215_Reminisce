/**
 * Grey placeholder shapes shown while data loads, so the layout does not jump when it arrives.
 * `variant`: 'text' (a few lines), 'card' (photo + lines, like a memory card) or 'block'.
 * Hidden from screen readers; pair it with a Loading status or an aria-busy region.
 */
export function Skeleton({ variant = 'text', lines = 3, count = 1 }) {
  const one = (key) => {
    if (variant === 'block') return <div key={key} className="skeleton skeleton--block" />
    const text = Array.from({ length: lines }, (_, i) => <div key={i} className="skeleton skeleton--line" />)
    if (variant === 'card') {
      return (
        <div key={key} className="skeleton-card">
          <div className="skeleton skeleton--photo" />
          <div className="skeleton-card__text">{text}</div>
        </div>
      )
    }
    return (
      <div key={key} className="skeleton-text">
        {text}
      </div>
    )
  }
  return (
    <div className="skeletons" aria-hidden="true" data-testid="skeleton">
      {Array.from({ length: count }, (_, i) => one(i))}
    </div>
  )
}
