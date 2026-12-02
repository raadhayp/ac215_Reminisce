import { Icon } from './Icon.jsx'

/**
 * The one button. `variant`: primary (one per view), secondary (default), quiet, danger.
 * `busy` disables it and swaps in `busyLabel`, so the label always says what is happening.
 * Any other prop (type, onClick, aria-*) goes straight to the <button>.
 */
export function Button({
  variant = 'secondary',
  size = 'md',
  block = false,
  icon,
  busy = false,
  busyLabel,
  type = 'button',
  className = '',
  disabled,
  children,
  ...rest
}) {
  const classes = ['btn', `btn--${variant}`, `btn--${size}`, block && 'btn--block', className].filter(Boolean)
  return (
    <button
      type={type}
      className={classes.join(' ')}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...rest}
    >
      {busy ? <span className="spinner spinner--inline" aria-hidden="true" /> : icon && <Icon name={icon} size={20} />}
      <span>{busy && busyLabel ? busyLabel : children}</span>
    </button>
  )
}
