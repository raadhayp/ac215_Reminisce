// Provenance badges: what the family said vs. what a model guessed vs. disagreements.

const KINDS = {
  verified: { icon: '✓', label: 'Verified' },
  unverified: { icon: '○', label: 'Unverified' },
  conflict: { icon: '!', label: 'Family members disagree' },
}

export function FactBadge({ kind, count }) {
  const { icon, label } = KINDS[kind]
  return (
    <span className={`badge badge--${kind}`} title={label}>
      <span className="badge__icon" aria-hidden="true">
        {icon}
      </span>
      {count !== undefined ? (
        <>
          {count} <span className="sr-only">{label.toLowerCase()}</span>
        </>
      ) : (
        label
      )}
    </span>
  )
}
