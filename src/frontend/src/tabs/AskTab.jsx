import { PageHeader } from '../components/PageHeader.jsx'
import { ComingSoon } from '../components/States.jsx'

// Placeholder: question answering over the family's memories, with citations, is built next.
export default function AskTab() {
  return (
    <section aria-label="Ask">
      <PageHeader title="Ask">Ask a question about the family&apos;s memories and see which memories the answer comes from.</PageHeader>
      <ComingSoon title="Ask" icon="ask">
        Until then, Search finds the memories closest to your words.
      </ComingSoon>
    </section>
  )
}
