import { Children, cloneElement, useId } from 'react'

/**
 * Label + one control + optional hint, wired together for screen readers:
 * the control gets an id and aria-describedby pointing at the hint.
 * `children` must be a single input, select or textarea element.
 */
export function Field({ label, hint, optional = false, className = '', children }) {
  const id = useId()
  const hintId = hint ? `${id}-hint` : null
  const control = Children.only(children)
  const describedBy = [control.props['aria-describedby'], hintId].filter(Boolean).join(' ') || undefined
  return (
    <div className={`field ${className}`.trim()}>
      <label className="field__label" htmlFor={id}>
        {label}
        {optional && <span className="field__optional"> (optional)</span>}
      </label>
      {cloneElement(control, {
        id,
        'aria-describedby': describedBy,
      })}
      {hint && (
        <p className="field__hint" id={hintId}>
          {hint}
        </p>
      )}
    </div>
  )
}
