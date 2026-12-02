-- Milestone 4, acting on review decisions. Idempotent: runs after init.sql, m4.sql and m4_a.sql
-- on a fresh database, and on an existing one (Cloud SQL) without touching data.

-- A retired fact is kept for the audit trail but no longer counts anywhere (chunk, hints,
-- recall features, review queue, memory view): every reader filters `retired_at IS NULL`.
--   'undone'       the verified copy a confirmation made, retired when the reviewer undid it
--   'wrong_photo'  a detail from a voice note the family said is not about its photo
ALTER TABLE facts ADD COLUMN IF NOT EXISTS retired_at timestamptz;
ALTER TABLE facts ADD COLUMN IF NOT EXISTS retired_reason text;
ALTER TABLE facts DROP CONSTRAINT IF EXISTS facts_retired_reason_check;
ALTER TABLE facts ADD CONSTRAINT facts_retired_reason_check
    CHECK ((retired_at IS NULL) = (retired_reason IS NULL)
           AND retired_reason IN ('undone', 'wrong_photo'));

-- 'undo' is a decision too: it is appended, so a fact's latest review says it was undone and the
-- earlier decision stays in the history.
ALTER TABLE fact_reviews DROP CONSTRAINT IF EXISTS fact_reviews_decision_check;
ALTER TABLE fact_reviews ADD CONSTRAINT fact_reviews_decision_check
    CHECK (decision IN ('confirm', 'reject', 'unsure', 'undo'));
