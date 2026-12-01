import { PageHeader } from '../components/PageHeader.jsx'
import { ComingSoon } from '../components/States.jsx'

// Placeholder: recall support progress across sessions is built next.
export default function ProgressTab() {
  return (
    <section aria-label="Progress">
      <PageHeader title="Progress">How practice sessions have gone over time, memory by memory.</PageHeader>
      <ComingSoon title="Progress" icon="progress">
        Each finished session will appear here with how much support each memory needed.
      </ComingSoon>
    </section>
  )
}
