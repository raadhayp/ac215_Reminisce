# Data integrity: model guesses vs. confirmed facts

What keeps a model's guess apart from what a family member confirmed, from the database to the
search index, the Ask prompt, practice cues and the screen. Each invariant names where it is
enforced and the test that proves it (all run in `make test` / `make test-frontend`).

| Invariant | Enforced in | Proved by |
|---|---|---|
| **(a1)** Only family input is ever `verified`; model output (transcript, vision, LLM) is stored unverified | `db/init.sql:174` (CHECK `only_family_facts_verified`); `src/data-processor/steps/extract.py:116` (`classify`) | `data-processor/tests/test_extract.py::test_transcript_and_scene_sources_stay_unverified` |
| **(a2)** Confirming never flips the model row: a new `family_upload` copy is inserted with the reviewer as source | `src/api-service/review.py:177` (`_confirm`) | `api-service/tests/test_review.py::test_confirm_adds_a_verified_family_copy_and_never_flips_the_model_fact` |
| **(a3)** A guessed place or person is labelled `(unverified)` in the chunk that Search shows and Ask sends to the model; plain only once confirmed | `src/common/reminisce_common/chunks.py:79` (`label`, template `event-v3`); prompt `src/api-service/prompts/chat_v1.md:13` | `common/tests/test_chunks.py::test_model_guessed_place_and_people_are_marked_unverified`, `api-service/tests/test_review.py::test_place_guess_is_labelled_until_confirmed_and_search_follows_every_decision` |
| **(a4)** Practice cues and the offline Ask template use verified, undisputed facts only | `src/api-service/hints.py:35` (`usable`), `src/api-service/sessions.py:95`; `src/api-service/chat.py:172` | `api-service/tests/test_hints.py::test_ladder_has_four_levels_from_verified_facts_only`, `api-service/tests/test_chat.py::test_template_answer_shows_only_verified_facts` |
| **(a5)** The Memories view marks a date, place or person no family member gave | `src/frontend/src/tabs/GraphTab.jsx:30` (`unverifiedMark`, `personDoubt`); people: `verified` from `src/api-service/queries.py` (`memories`); badges in `components/FactBadge.jsx` | `src/frontend/src/tabs/tabs.test.jsx` › "marks a date or place no family member gave as unverified", "marks a person no family member named as unverified"; `api-service/tests/test_api.py::test_memory_people_are_verified_only_when_a_family_member_named_them` |
| **(b)** Confirm, reject, undo, merge and "wrong photo" rebuild and re-embed the event's one chunk in the same transaction; rejected and retired values leave it | `src/common/reminisce_common/chunks.py:108` (`rebuild_chunk`, upsert on `event_id`); called at `review.py:311,413,544`, `media_flags.py:140` | `test_review.py::test_place_guess_is_labelled_until_confirmed_and_search_follows_every_decision` (stored embedding = embedding of the stored text, `/retrieve` and the Ask prompt see the new text after every decision), `test_review.py::test_undo_confirm_retires_the_copy_and_requeues_the_fact`, `test_review.py::test_merge_person_moves_everything_to_the_kept_person`, `test_media_flags.py::test_wrong_photo_detaches_the_voice_note` |
| **(c1)** A later upload linked to a reviewed memory adds facts but never changes a verified row, and the rebuilt chunk keeps reviews | `src/data-processor/orchestrator.py:319` (`_merge_into_event` only inserts; dedupe at `:345`), `:711` (shared `rebuild_chunk`) | `data-processor/tests/test_integration.py::test_a_new_upload_never_undoes_a_family_review` |
| **(c2)** A processed item is never processed again; re-running the collector re-queues only `failed` items | `orchestrator.py:794`; `src/data-collector/register.py:101` | `test_integration.py::test_a_done_item_is_not_processed_again`, `data-collector/tests/test_main.py::test_rerunning_the_collector_never_requeues_a_processed_item` |
| **(d)** A private family's memories, chunks, media and review queue reach only its members; search and Ask filter by `family_id` | `src/api-service/deps.py:61` (`require_family`, on every `/families/{id}/…` route and `/retrieve`); `src/api-service/retrieval.py:25` | `test_auth.py::test_a_private_memory_never_reaches_a_non_member`, `test_auth.py::test_every_family_route_checks_access`, `test_chat.py::test_retrieval_never_cites_another_family` |

## Found and fixed in this audit

- **A model guess read as fact.** When nobody typed a place, the processor fills the memory's
  place from the model (`orchestrator.py:636`), and its people include names only a voice note
  or model mentioned. The chunk printed them as plain `Place:` / `People:` lines, so Search and
  the Ask prompt (which tells the model that only lines marked "unverified" are guesses) showed
  a guess as confirmed, and the Memories card did the same with the place and date. Now the
  chunk and the card mark them `(unverified)` until a family member gives that value. The seed
  families' chunks are byte-for-byte unchanged (every seed place and person is family-given).

## Known limits (not changed)

- The memory's `title`, `summary` and date are written when it is created and not rewritten when
  a later upload brings a verified value; the summary is labelled model-written, and the date
  and place are now marked, but the stored values still show the first guess.
- "Wrong photo" retires every fact from a voice note added after its photo, including a copy a
  reviewer confirmed; for a voice note uploaded together with the photo, a confirmed copy stays.
- Merging a person moves links and sources, but `person` facts keep the old name as their value.
- Existing chunks are rebuilt only on the next review decision or upload, so a database ingested
  before the `event-v3` template keeps the old text until then; re-ingest (`make clean && make run`)
  to apply it everywhere.
