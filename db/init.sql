-- Reminisce memory graph schema (PostgreSQL 17 + pgvector).
--
-- Relational tables form the graph: people <-> memory_events <-> media_items,
-- with facts as the provenance layer (who said what, verified or not).
-- Every table that holds family data has a family_id column and an index on it,
-- so every query can (and must) be scoped to one family.
--
-- Runs once, automatically, when the postgres container initialises an empty volume.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;  -- for older servers; gen_random_uuid() is built in since PG13

-- Who uploaded an item, normalized ("  Ann  Lee" and "ann lee" are one person). Used as part
-- of media_items' key, so the same photo from two relatives is two accounts, not one.
CREATE FUNCTION uploader_key(name text) RETURNS text
    LANGUAGE sql IMMUTABLE PARALLEL SAFE
    RETURN lower(regexp_replace(btrim(name), '\s+', ' ', 'g'));

-- One row per data-collector run: which data version and model versions produced the graph.
CREATE TABLE pipeline_runs (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    data_version  text NOT NULL,
    git_commit    text NOT NULL,
    models        jsonb NOT NULL DEFAULT '{}'::jsonb,
    counts        jsonb NOT NULL DEFAULT '{}'::jsonb,
    status        text NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running', 'succeeded', 'failed'))
);

CREATE TABLE families (
    id                     text PRIMARY KEY,  -- readable slug, e.g. 'fam-okafor'
    name                   text NOT NULL,
    -- Consent to send this family's media and notes to external model APIs (OpenAI).
    -- Off by default: without it the processor never calls an external model for this
    -- family, even with MOCK_MODELS=false (it replays recorded outputs or uses stubs).
    allow_external_models  boolean NOT NULL DEFAULT false,
    created_at             timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE people (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id              text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    canonical_name         text NOT NULL,
    aliases                text[] NOT NULL DEFAULT '{}',
    relationship_to_focal  text,
    birth_year             int,
    is_focal               boolean NOT NULL DEFAULT false,
    -- true when the pipeline created this person from a mention it could not match;
    -- a family member should confirm who this is.
    needs_confirmation     boolean NOT NULL DEFAULT false,
    created_at             timestamptz NOT NULL DEFAULT now(),
    UNIQUE (family_id, canonical_name)
);
CREATE INDEX people_family_idx ON people (family_id);

CREATE TABLE media_items (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id           text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    kind                text NOT NULL CHECK (kind IN ('photo', 'audio')),
    uri                 text NOT NULL,
    sha256              text NOT NULL,
    uploader_person_id  uuid REFERENCES people(id),
    -- A voice note uploaded together with a photo points at that photo; the
    -- processor handles the pair as one upload.
    parent_media_id     uuid REFERENCES media_items(id) ON DELETE CASCADE,
    -- The uploader's notes and structured fields, exactly as supplied.
    family_notes        jsonb NOT NULL DEFAULT '{}'::jsonb,
    uploader_key        text GENERATED ALWAYS AS
                            (uploader_key(family_notes->>'uploader_name')) STORED,
    -- Perceptual hash of a photo (64-bit pHash, hex), set by the processor. Near-identical
    -- images (re-saved, resized, re-scanned) have hashes a few bits apart.
    phash               text,
    source              text NOT NULL CHECK (source IN ('synthetic', 'generated', 'real', 'upload')),
    status              text NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'processing', 'done', 'failed')),
    error               text,
    pipeline_run_id     uuid REFERENCES pipeline_runs(id),
    -- clock_timestamp (not now) so items registered in one transaction keep their order,
    -- which makes the processor's batch order deterministic.
    created_at          timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    -- Re-registering the same file by the same uploader is a no-op; the same file from
    -- another family member is a new item (their own account of the memory).
    UNIQUE NULLS NOT DISTINCT (family_id, sha256, uploader_key)
);
CREATE INDEX media_items_family_idx ON media_items (family_id);
CREATE INDEX media_items_status_idx ON media_items (status);
CREATE INDEX media_items_parent_idx ON media_items (parent_media_id);

-- Speech-to-text output plus voice features computed from word timestamps.
CREATE TABLE transcripts (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    media_item_id    uuid NOT NULL UNIQUE REFERENCES media_items(id) ON DELETE CASCADE,
    model            text NOT NULL,
    text             text NOT NULL,
    raw_json         jsonb NOT NULL,
    duration_s       real,
    speech_rate_wpm  real,
    pause_count      int,
    mean_pause_ms    real,
    max_pause_ms     real,
    avg_logprob      real,
    low_confidence   boolean NOT NULL DEFAULT false,
    created_at       timestamptz NOT NULL DEFAULT now()
);

-- Vision-model scene description. Always unverified; scene fields only (no names, no dates).
CREATE TABLE scene_descriptions (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    media_item_id  uuid NOT NULL UNIQUE REFERENCES media_items(id) ON DELETE CASCADE,
    model          text NOT NULL,
    setting        text,
    activities     text[] NOT NULL DEFAULT '{}',
    objects        text[] NOT NULL DEFAULT '{}',
    num_people     int,
    approx_era     text,
    mood           text,
    raw_json       jsonb NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE memory_events (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id         text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    title             text NOT NULL,
    summary           text NOT NULL,
    approx_date       text,  -- 'YYYY', 'YYYY-MM', 'YYYY-MM-DD' or 'YYYYs'
    date_precision    text NOT NULL DEFAULT 'unknown'
                      CHECK (date_precision IN ('day', 'month', 'year', 'decade', 'unknown')),
    place             text,
    life_period       text NOT NULL DEFAULT 'unknown'
                      CHECK (life_period IN ('childhood', 'young_adult', 'midlife', 'recent', 'unknown')),
    emotional_weight  int CHECK (emotional_weight BETWEEN 1 AND 5),
    pipeline_run_id   uuid REFERENCES pipeline_runs(id),
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX memory_events_family_idx ON memory_events (family_id);

CREATE TABLE event_people (
    event_id   uuid NOT NULL REFERENCES memory_events(id) ON DELETE CASCADE,
    person_id  uuid NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    role       text NOT NULL DEFAULT 'participant',
    PRIMARY KEY (event_id, person_id)
);
CREATE INDEX event_people_person_idx ON event_people (person_id);

CREATE TABLE event_media (
    event_id       uuid NOT NULL REFERENCES memory_events(id) ON DELETE CASCADE,
    media_item_id  uuid NOT NULL REFERENCES media_items(id) ON DELETE CASCADE,
    PRIMARY KEY (event_id, media_item_id)
);
CREATE INDEX event_media_media_idx ON event_media (media_item_id);

-- Provenance layer: every detail about an event, with where it came from.
-- Only family_upload facts may be verified. Disagreeing facts share a conflict_group
-- and are never auto-resolved.
CREATE TABLE facts (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id         text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    event_id          uuid NOT NULL REFERENCES memory_events(id) ON DELETE CASCADE,
    media_item_id     uuid REFERENCES media_items(id) ON DELETE CASCADE,
    field             text NOT NULL,
    value             text NOT NULL,
    source            text NOT NULL
                      CHECK (source IN ('family_upload', 'transcript', 'vlm', 'llm_inferred')),
    source_person_id  uuid REFERENCES people(id),
    verified          boolean NOT NULL DEFAULT false,
    conflict_group    uuid,
    pipeline_run_id   uuid REFERENCES pipeline_runs(id),
    created_at        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT only_family_facts_verified CHECK (NOT verified OR source = 'family_upload')
);
CREATE INDEX facts_family_idx ON facts (family_id);
CREATE INDEX facts_event_idx ON facts (event_id);

-- Pairs of events that might be the same memory but were not linked automatically: close in
-- similarity, or the same photo with dates too far apart. Logged only; nothing acts on them
-- yet. A family's decision (same / different / unsure) becomes labeled data for recalibrating
-- linking, and a pair decided "different" is never logged again.
CREATE TABLE duplicate_candidates (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id   text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    event_a     uuid NOT NULL REFERENCES memory_events(id) ON DELETE CASCADE,
    event_b     uuid NOT NULL REFERENCES memory_events(id) ON DELETE CASCADE,
    similarity  real NOT NULL,
    signals     jsonb NOT NULL DEFAULT '{}'::jsonb,
    status      text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'same', 'different', 'unsure')),
    decided_by  text,
    decided_at  timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (event_a < event_b),  -- one row per unordered pair
    UNIQUE (family_id, event_a, event_b)
);
CREATE INDEX duplicate_candidates_family_idx ON duplicate_candidates (family_id, status);

-- Retrieval units: one memory event = one chunk = one embedding.
CREATE TABLE memory_chunks (
    event_id                uuid PRIMARY KEY REFERENCES memory_events(id) ON DELETE CASCADE,
    family_id               text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    chunk_text              text NOT NULL,
    embedding               vector(384) NOT NULL,
    embedding_model         text NOT NULL,
    chunk_strategy_version  text NOT NULL,
    pipeline_run_id         uuid REFERENCES pipeline_runs(id),
    updated_at              timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX memory_chunks_family_idx ON memory_chunks (family_id);
CREATE INDEX memory_chunks_embedding_idx ON memory_chunks
    USING hnsw (embedding vector_cosine_ops);

-- Recall sessions, baseline or adaptive.
CREATE TABLE sessions (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id    text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    kind         text NOT NULL CHECK (kind IN ('baseline', 'adaptive')),
    started_at   timestamptz NOT NULL DEFAULT now(),
    ended_at     timestamptz,
    stop_reason  text
);
CREATE INDEX sessions_family_idx ON sessions (family_id);

-- One cue shown to the person and what happened. The adaptive policy's history features;
-- simulated sessions use the same columns for training.
CREATE TABLE recall_attempts (
    id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id               uuid NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    family_id                text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    event_id                 uuid NOT NULL REFERENCES memory_events(id) ON DELETE CASCADE,
    hint_level               int NOT NULL CHECK (hint_level BETWEEN 0 AND 3),
    outcome                  text CHECK (outcome IN ('unaided', 'hinted', 'missed', 'incorrect')),
    resonance                text CHECK (resonance IN ('high', 'medium', 'low')),
    response_latency_ms      int,
    days_since_last_attempt  real,
    created_at               timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX recall_attempts_family_idx ON recall_attempts (family_id);
CREATE INDEX recall_attempts_event_idx ON recall_attempts (event_id);
