import { Badge } from './Badge.jsx'

// Provenance badges: what the family said vs. what a model guessed vs. disagreements.
// The icon shape differs as well as the colour (tick, dashed ring, warning), so it reads without colour.
const KINDS = {
  verified: { icon: 'check', label: 'Verified' },
  unverified: { icon: 'unverified', label: 'Unverified' },
  conflict: { icon: 'alert', label: 'Family members disagree' },
}

/** Badge for one kind of fact. With `count`, shows the number and keeps the label for screen readers. */
export function FactBadge({ kind, count }) {
  const { icon, label } = KINDS[kind]
  return (
    <Badge tone={kind} icon={icon} title={label}>
      {count !== undefined ? (
        <>
          {count} <span className="sr-only">{label.toLowerCase()}</span>
        </>
      ) : (
        label
      )}
    </Badge>
  )
}
