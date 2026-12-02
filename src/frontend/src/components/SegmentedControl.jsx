import { useId } from 'react'
import { Icon } from './Icon.jsx'

/**
 * Pick one of a few options (a role, a session type, an outcome). Built on native radio
 * buttons, so arrow keys, form semantics and screen readers work without extra code.
 * `options`: [{ value, label, hint?, icon? }]. `layout`: 'row' (segmented bar) or 'stack' (big choices).
 * `hideLegend` keeps the legend for screen readers only.
 */
export function SegmentedControl({
  legend,
  options,
  value,
  onChange,
  name,
  layout = 'row',
  hideLegend = false,
  className = '',
}) {
  const autoName = useId()
  return (
    <fieldset className={`segmented segmented--${layout} ${className}`.trim()}>
      <legend className={hideLegend ? 'sr-only' : 'segmented__legend'}>{legend}</legend>
      <div className="segmented__options">
        {options.map((o) => (
          <label key={o.value} className={`segmented__option ${value === o.value ? 'is-on' : ''}`}>
            <input
              type="radio"
              name={name || autoName}
              value={o.value}
              checked={value === o.value}
              onChange={() => onChange(o.value)}
            />
            {o.icon && <Icon name={o.icon} size={20} />}
            <span className="segmented__text">
              <span className="segmented__label">{o.label}</span>
              {o.hint && <span className="segmented__hint">{o.hint}</span>}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}
