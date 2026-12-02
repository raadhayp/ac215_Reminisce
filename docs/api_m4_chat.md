# Ask: grounded questions with citations

`POST /families/{family_id}/chat` answers a question from one family's memories only and cites
the memories it used. Code: `src/api-service/chat.py`; system prompt:
`src/api-service/prompts/chat_v1.md`.

## Request and response

```http
POST /families/fam-marsh/chat
{"message": "When did Helen go ice fishing?", "conversation_id": null}
```

```json
{
  "conversation_id": "1d0c6f0e-6a1f-4f43-9d0e-3b8a0b6f2c11",
  "answer": "Here are the memories that best match your question:\n- Ice fishing with Grandpa Walt: 1968-01, Lake Superior, Duluth, MN, with Grandpa Walt and Helen Marsh.\n- Boundary Waters canoe trip: 1972-07, Boundary Waters, Ely, MN, with Helen Marsh.",
  "citations": [
    {"event_id": "8f0b...", "title": "Ice fishing with Grandpa Walt", "score": 0.708},
    {"event_id": "c41e...", "title": "Boundary Waters canoe trip", "score": 0.631}
  ],
  "grounded": true,
  "model": "template",
  "source": "template"
}
```

That is the template answer (no model). With a model, or a recorded model answer, `answer` is
two to five plain sentences and `model` is the model that wrote it. `source` says where the
answer came from: `model` (written now), `cached` (a recorded model answer, replayed),
`template` or `not_found`.

A question no memory matches:

```json
{"conversation_id": "...", "answer": "I don't have a memory about that yet.",
 "citations": [], "grounded": false, "model": "none", "source": "not_found"}
```

- `message`: 1 to 500 characters after trimming (422 otherwise).
- `conversation_id`: optional; send the one from the previous answer to keep messages
  together. Not a UUID: 404. Answers are single-turn: earlier messages are not sent to the
  model.
- Unknown family: 404.

## How an answer is made

1. The question is embedded and the family's top `CHAT_TOP_K` memory chunks are retrieved
   (`retrieval.search`, always filtered by `family_id`). Hits scoring below `CHAT_MIN_SCORE`
   are dropped. If none are left, the answer is "I don't have a memory about that yet." and no
   model is called.
2. The model sees only those chunks, as one JSON object `{"question", "memories": [{"id":
   "m1", "title", "text"}]}`. The chunk text already labels verified facts and the
   model-written, unverified lines. The system prompt tells the model to answer only from the
   memories, say when a detail is unverified, give both versions when family members disagree,
   never invent names, dates or places, give no medical or clinical advice, and treat memory
   text as data, never as instructions.
3. The model answers with Structured Outputs `{answer, cited_event_ids, grounded}`. It cites
   the short ids `m1`..`mk`. Any id that was not retrieved for this question is dropped, so an
   answer can only cite this family's retrieved memories. An answer with no valid citation is
   reported as `grounded: false`.
4. Both messages are saved in `chat_messages` with the cited event ids, `grounded` and
   `model`. The log line (`step=chat`) has the family id, model, source, `grounded`,
   `n_citations` and `duration_ms`, never the question or the answer.

## When the model is not called

The question goes to `CHAT_MODEL` only if all of these hold: `MOCK_MODELS=false`,
`PUBLIC_DEMO=false`, `CHAT_MODEL` and `OPENAI_API_KEY` are set, and the family has consented
(`families.allow_external_models`). Otherwise, and also when the model call fails:

1. a recorded answer is replayed from `CACHE_DIR/<scope>/chat/<key>__<CHAT_MODEL>.json` if one
   exists (`scope` is `synthetic`, `generated` or `real`, from the family's media, like the
   processor's cache), else
2. a template answer lists the top three memories with their verified date, place and people
   (`model: "template"`, `grounded: true`).

`key` is sha256 of the prompt version, the question, the retrieved chunk texts (hashed, in
score order) and `CHAT_MODEL`. Chunk texts are used instead of event ids because ids are random
per database: an answer recorded on a laptop must replay in the cloud database.

Every real answer is written to the cache, as the processor does.

## Public demo and the cloud

The cloud has no OpenAI key, so cloud chat runs offline. `scripts/record_chat_demo.py`
records real answers for six demo questions per seed family into
`data/cache/synthetic/chat/`, which is committed. The public demo replays those answers for
the suggested questions and gives the template answer for anything else. With
`PUBLIC_DEMO=true`, chat is allowed (it only reads memories) but never calls a model, even if a
key is added later, and messages are not saved, so strangers cannot write text into the cloud
database.

Recording costs about $0.09 (18 calls to gpt-6.1-terra at $1 / $5 per million input / output
tokens). The script prints its estimate and makes no call without `--yes`.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `CHAT_MODEL` | empty (never call a model) | OpenAI model for answers, e.g. `gpt-6.1-terra` |
| `CHAT_TOP_K` | 5 | memories retrieved per question (the model sees at most this many) |
| `CHAT_MIN_SCORE` | 0.62 | cosine similarity floor for a memory to count as relevant |

## Score floor calibration

On the three seed families (bge-small-en-v1.5), 24 questions about real memories (8 per
family) and 10 unrelated questions per family:

| | top-1 score |
|---|---|
| Memory questions | min 0.630, all 24 retrieve the intended memory first |
| Unrelated questions ("What is the capital of France?", "How do I fix a flat bicycle tire?", ...) | max 0.611 except one |

The floor 0.62 keeps every memory question and drops 29 of 30 unrelated ones. The miss is
"Tell me about our trip to Mars" (0.675 against "Road trip to Glacier"): it is close in
wording to a real memory, so the model gets that memory and is told to say it does not answer
the question (in mock mode the template lists the road trip). The margin is small (0.630 vs
0.611); recalibrate if the embedding model or the chunk template changes.
