import { Children, cloneElement, useId } from 'react'

/**
 * Label + one control + optional hint and error, wired together for screen readers:
 * the control gets an id, aria-describedby (hint and error) and aria-invalid when there is an error.
 * `children` must be a single input, select or textarea element.
 */
export function Field({ label, hint, error, optional = false, className = '', children }) {
  const id = useId()
  const hintId = hint ? `${id}-hint` : null
  const errorId = error ? `${id}-error` : null
  const control = Children.only(children)
  const describedBy = [control.props['aria-describedby'], hintId, errorId].filter(Boolean).join(' ') || undefined
  return (
    <div className={`field ${error ? 'field--error' : ''} ${className}`.trim()}>
      <label className="field__label" htmlFor={id}>
        {label}
        {optional && <span className="field__optional"> (optional)</span>}
      </label>
      {cloneElement(control, {
        id,
        'aria-describedby': describedBy,
        'aria-invalid': error ? true : undefined,
      })}
      {hint && (
        <p className="field__hint" id={hintId}>
          {hint}
        </p>
      )}
      {error && (
        <p className="field__error" id={errorId}>
          {error}
        </p>
      )}
    </div>
  )
}
