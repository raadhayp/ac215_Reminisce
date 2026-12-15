import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import { useApi } from '../useApi.js'
import { Badge } from '../components/Badge.jsx'
import { Button } from '../components/Button.jsx'
import { Card } from '../components/Card.jsx'
import { Field } from '../components/Field.jsx'
import { Icon } from '../components/Icon.jsx'
import { PageHeader } from '../components/PageHeader.jsx'
import { Sheet } from '../components/Sheet.jsx'
import { Async, Empty, ErrorState, Loading } from '../components/States.jsx'
import { MemoryDetail } from './GraphTab.jsx'
// The hand-made families' questions have recorded answers (scripts/record_chat_demo.py reads this file).
import SUGGESTIONS from './askSuggestions.json'

const MAX = 500
const SHOWN_SUGGESTIONS = 3 // a few at a time, so the box stays close on a phone
const EMPTY_THREAD = { conversationId: null, turns: [] }

/** One line under an answer saying how it was made (honest about when no AI model was used). */
function madeBy({ source, model }) {
  if (source === 'not_found') return 'No memory matched closely enough, so no AI model was asked.'
  if (source === 'template') return 'Listed straight from the memories, without an AI model.'
  if (source === 'cached') return `A recorded answer from ${model}, replayed.`
  return `Written by ${model} from the memories listed.`
}

/** Answer text; lines starting "- " (the template's list of memories) become a real list. */
function AnswerText({ text }) {
  const lines = text.split('\n')
  const items = lines.filter((l) => l.startsWith('- '))
  const prose = lines.filter((l) => !l.startsWith('- ')).join('\n')
  return (
    <>
      {prose && <p className="ask__text">{prose}</p>}
      {items.length > 0 && (
        <ul className="ask__list">
          {items.map((l, i) => (
            <li key={i}>{l.slice(2)}</li>
          ))}
        </ul>
      )}
    </>
  )
}

function Answer({ reply, onOpen }) {
  const { answer, citations, grounded } = reply
  return (
    <Card as="article" className="ask__answer" aria-label="Answer">
      <Badge tone={grounded ? 'verified' : 'neutral'} icon={grounded ? 'check' : 'search'}>
        {grounded ? "From your family's memories" : 'No memory found'}
      </Badge>
      <AnswerText text={answer} />
      {citations.length > 0 && (
        <div className="ask__sources">
          <h3>Memories used</h3>
          <ul className="chips">
            {citations.map((c) => (
              <li key={c.event_id}>
                <button
                  type="button"
                  className="chip chip--button ask__cite"
                  aria-haspopup="dialog"
                  onClick={() => onOpen(c)}
                >
                  <Icon name="memories" size={18} />
                  {c.title}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="fineprint">{madeBy(reply)}</p>
    </Card>
  )
}

/** The cited memory, loaded fresh so it shows the current photo and facts. */
function CitedMemory({ familyId, eventId }) {
  const load = useCallback(() => api.memory(familyId, eventId), [familyId, eventId])
  const memory = useApi(load)
  return (
    <Async result={memory} loadingLabel="Opening the memory…" emptyTitle="Memory not found">
      {(m) => <MemoryDetail memory={m} />}
    </Async>
  )
}

export default function AskTab({ familyId }) {
  // The conversation lives only in this component: App remounts the tab when you leave Ask or
  // switch family, which clears it. Keyed by family so a reply that lands late goes to its own thread.
  const [threads, setThreads] = useState({})
  const [draft, setDraft] = useState('')
  const [open, setOpen] = useState(null)
  const nextId = useRef(0)
  const endRef = useRef(null)
  const thread = threads[familyId] || EMPTY_THREAD
  const busy = thread.turns.some((t) => t.status === 'loading')
  const asked = new Set(thread.turns.map((t) => t.question))
  const suggestions = (SUGGESTIONS[familyId] || []).filter((q) => !asked.has(q)).slice(0, SHOWN_SUGGESTIONS)
  const last = thread.turns.at(-1)

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' })
  }, [thread.turns.length, last?.status])

  const update = (fid, change) => setThreads((all) => ({ ...all, [fid]: change(all[fid] || EMPTY_THREAD) }))

  /** Ask `text` (or the draft). `retryId` re-asks a turn that failed, in place. */
  async function ask(text, retryId) {
    const question = (text ?? draft).trim()
    if (!question || busy) return
    const fid = familyId
    const id = retryId ?? ++nextId.current
    update(fid, (th) => ({
      ...th,
      turns: retryId
        ? th.turns.map((t) => (t.id === id ? { ...t, status: 'loading' } : t))
        : [...th.turns, { id, question, status: 'loading' }],
    }))
    if (text === undefined) setDraft('')
    const setTurn = (patch, conversationId) =>
      update(fid, (th) => ({
        conversationId: conversationId ?? th.conversationId,
        turns: th.turns.map((t) => (t.id === id ? { ...t, ...patch } : t)),
      }))
    try {
      const reply = await api.chat(fid, question, thread.conversationId)
      setTurn({ status: 'done', reply }, reply.conversation_id)
    } catch (error) {
      setTurn({ status: 'error', error })
    }
  }

  const announcement =
    last?.status === 'done'
      ? last.reply.grounded
        ? `Answer ready, from ${last.reply.citations.length} ${last.reply.citations.length === 1 ? 'memory' : 'memories'}.`
        : 'No memory found for that question.'
      : ''

  return (
    <section className="ask" aria-label="Ask">
      <PageHeader title="Ask">
        Ask a question about the family&apos;s memories. Answers come only from what the family has shared, and show
        which memories they use. An outside AI model (OpenAI) may write the answer.
      </PageHeader>

      {thread.turns.length === 0 ? (
        <Empty title="Ask about a memory" icon="ask">
          {suggestions.length > 0
            ? 'Try one of the questions below, or write your own.'
            : 'Write a question below, for example about a trip, a wedding or a first home.'}
        </Empty>
      ) : (
        <ol className="ask__thread" aria-label="Conversation">
          {thread.turns.map((t) => (
            <li key={t.id} className="ask__turn">
              <p className="ask__question">
                <span className="sr-only">You asked: </span>
                {t.question}
              </p>
              {t.status === 'loading' && <Loading label="Looking through the memories…" />}
              {t.status === 'error' && <ErrorState error={t.error} onRetry={() => ask(t.question, t.id)} />}
              {t.status === 'done' && <Answer reply={t.reply} onOpen={setOpen} />}
            </li>
          ))}
        </ol>
      )}
      <div ref={endRef} />
      <p className="sr-only" aria-live="polite">
        {announcement}
      </p>

      {suggestions.length > 0 && (
        <div className="search__examples ask__suggestions">
          <span>Try</span>
          {suggestions.map((q) => (
            <button key={q} type="button" className="chip chip--button" disabled={busy} onClick={() => ask(q)}>
              {q}
            </button>
          ))}
        </div>
      )}

      <form
        className="ask__form"
        onSubmit={(e) => {
          e.preventDefault()
          ask()
        }}
      >
        <Field label="Your question" hint={`Enter to send, Shift+Enter for a new line. ${draft.length} / ${MAX}`}>
          <textarea
            rows={2}
            maxLength={MAX}
            value={draft}
            placeholder="e.g. Where did Mom and Dad meet?"
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                ask()
              }
            }}
          />
        </Field>
        <Button variant="primary" icon="ask" type="submit" disabled={!draft.trim()} busy={busy} busyLabel="Asking…">
          Ask
        </Button>
      </form>

      {open && (
        <Sheet title={open.title} onClose={() => setOpen(null)}>
          <CitedMemory familyId={familyId} eventId={open.event_id} />
        </Sheet>
      )}
    </section>
  )
}
