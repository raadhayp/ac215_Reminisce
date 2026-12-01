import { Icon } from './Icon.jsx'

/**
 * A small status label. `tone`: neutral, accent, verified, unverified, conflict, danger.
 * Colour is never the only signal: pass an `icon`, words, or both.
 */
export function Badge({ tone = 'neutral', icon, title, children }) {
  return (
    <span className={`badge badge--${tone}`} title={title}>
      {icon && <Icon name={icon} size={16} className="badge__icon" />}
      {children}
    </span>
  )
}
