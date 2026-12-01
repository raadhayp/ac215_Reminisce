-- Milestone 4, backend fixes. Idempotent (IF NOT EXISTS): runs after init.sql and m4.sql on a
-- fresh database, and on an existing one (Cloud SQL) without touching data.

-- The hint level a cue started at. hint_level is where it ended; the recall model's label
-- needs the start (only cues that started at the open prompt count as unaided recall).
-- NULL for attempts recorded before this column, or by clients that do not send it.
ALTER TABLE recall_attempts
    ADD COLUMN IF NOT EXISTS start_hint_level int CHECK (start_hint_level BETWEEN 0 AND 3);
