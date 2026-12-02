/**
 * A surface that groups one thing (a memory, a form, a panel). Not for page structure, and
 * never nested. `as` picks the element (section, article, aside…); `tone="sunken"` gives a
 * recessed panel for secondary content.
 */
export function Card({ as: Tag = 'div', tone = 'raised', className = '', children, ...rest }) {
  return (
    <Tag className={`card card--${tone} ${className}`.trim()} {...rest}>
      {children}
    </Tag>
  )
}
