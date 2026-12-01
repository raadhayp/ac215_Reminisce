-- Milestone 4 tables: family review of model facts, session scheduling, and chat history.
-- Idempotent (IF NOT EXISTS), so it runs on a fresh database after init.sql and on an
-- existing one (Cloud SQL) without touching data. Every table has family_id and an index.

-- A family member's decision about one fact. This is the audit trail. Confirming a model fact
-- does not flip its `verified` flag: the API inserts a new family_upload fact with the
-- reviewer as source_person_id, so only family input is ever verified. A fact whose latest
-- review is 'reject' is left out of the retrieval chunk.
CREATE TABLE IF NOT EXISTS fact_reviews (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id           text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    fact_id             uuid NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
    decision            text NOT NULL CHECK (decision IN ('confirm', 'reject', 'unsure')),
    reviewer_person_id  uuid NOT NULL REFERENCES people(id),
    confirmed_fact_id   uuid REFERENCES facts(id) ON DELETE SET NULL,
    created_at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS fact_reviews_family_idx ON fact_reviews (family_id);
CREATE INDEX IF NOT EXISTS fact_reviews_fact_idx ON fact_reviews (fact_id, created_at);

-- Planned recall sessions (no reminders are sent; the app lists what is due).
CREATE TABLE IF NOT EXISTS scheduled_sessions (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id      text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    scheduled_for  timestamptz NOT NULL,
    kind           text NOT NULL DEFAULT 'adaptive' CHECK (kind IN ('baseline', 'adaptive')),
    status         text NOT NULL DEFAULT 'scheduled'
                   CHECK (status IN ('scheduled', 'done', 'cancelled')),
    session_id     uuid REFERENCES sessions(id) ON DELETE SET NULL,
    created_by     text,
    note           text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS scheduled_sessions_family_idx
    ON scheduled_sessions (family_id, scheduled_for);

-- Questions asked in the Ask tab and the grounded answers, with the memories they cite.
CREATE TABLE IF NOT EXISTS chat_messages (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id        text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    conversation_id  uuid NOT NULL,
    role             text NOT NULL CHECK (role IN ('user', 'assistant')),
    content          text NOT NULL,
    cited_event_ids  uuid[] NOT NULL DEFAULT '{}',
    grounded         boolean,
    model            text,
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS chat_messages_family_idx
    ON chat_messages (family_id, conversation_id, created_at);
