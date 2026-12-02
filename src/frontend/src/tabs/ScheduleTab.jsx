import { PageHeader } from '../components/PageHeader.jsx'
import { ComingSoon } from '../components/States.jsx'

// Placeholder: planning upcoming sessions is built next.
export default function ScheduleTab() {
  return (
    <section aria-label="Schedule">
      <PageHeader title="Schedule">Plan the next sessions and see which memories are due for another visit.</PageHeader>
      <ComingSoon title="Schedule" icon="schedule">
        You will be able to add, start and cancel sessions here.
      </ComingSoon>
    </section>
  )
}
