import { PageHeader } from '../components/PageHeader.jsx'
import { ComingSoon } from '../components/States.jsx'

// Placeholder: the family review flow (confirm or correct model suggestions) is built next.
export default function ReviewTab() {
  return (
    <section aria-label="Review">
      <PageHeader title="Review">
        Check what the photo and voice models suggested. Only what a family member confirms becomes a verified fact.
      </PageHeader>
      <ComingSoon title="Review" icon="review">
        Soon you can confirm, correct or set aside each suggestion here.
      </ComingSoon>
    </section>
  )
}
