-- Milestone 4, backend fixes. Idempotent (IF NOT EXISTS): runs after init.sql and m4.sql on a
-- fresh database, and on an existing one (Cloud SQL) without touching data.

-- The hint level a cue started at. hint_level is where it ended; the recall model's label
-- needs the start (only cues that started at the open prompt count as unaided recall).
-- NULL for attempts recorded before this column, or by clients that do not send it.
ALTER TABLE recall_attempts
    ADD COLUMN IF NOT EXISTS start_hint_level int CHECK (start_hint_level BETWEEN 0 AND 3);

-- A photo whose voice note and notes do not seem to describe it (a possible swap), found by
-- the processor's media check (at first an absolute cosine threshold; now the relative MEDIA_MISMATCH_MARGIN swap test). Like a
-- duplicate candidate it changes nothing by itself: a family member marks it ok or wrong.
CREATE TABLE IF NOT EXISTS media_flags (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id      text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    media_item_id  uuid NOT NULL REFERENCES media_items(id) ON DELETE CASCADE,
    kind           text NOT NULL DEFAULT 'media_mismatch' CHECK (kind IN ('media_mismatch')),
    score          real NOT NULL,
    status         text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ok', 'wrong')),
    created_at     timestamptz NOT NULL DEFAULT now(),
    decided_at     timestamptz,
    UNIQUE (media_item_id, kind)
);
CREATE INDEX IF NOT EXISTS media_flags_family_idx ON media_flags (family_id, status);
