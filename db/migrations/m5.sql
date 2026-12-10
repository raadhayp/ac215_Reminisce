-- Milestone 5, accounts and private families. Idempotent: runs after init.sql and the m4
-- migrations on a fresh database, and on an existing one (Cloud SQL) without touching data.
--
-- A family with no rows in family_members is a demo family (the seed and synthetic families the
-- collector loads): anyone may read it, and the cloud demo refuses writes to it. A family with
-- members is private: only its members can read it or write to it (api-service deps.py).

CREATE TABLE IF NOT EXISTS accounts (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email          text NOT NULL UNIQUE CHECK (email = lower(email)),
    display_name   text NOT NULL,
    -- scrypt$<n>$<r>$<p>$<salt hex>$<hash hex> (api-service auth.py); never the password
    password_hash  text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS family_members (
    family_id   text NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    account_id  uuid NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    role        text NOT NULL CHECK (role IN ('owner', 'member')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (family_id, account_id)
);
CREATE INDEX IF NOT EXISTS family_members_account_idx ON family_members (account_id);

-- Server-side login sessions (not the practice `sessions` table): the browser holds a random
-- token in an HttpOnly cookie; only its SHA-256 is stored, so a database leak does not hand out
-- live sessions. Logout deletes the row.
CREATE TABLE IF NOT EXISTS login_sessions (
    token_hash  text PRIMARY KEY,
    account_id  uuid NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS login_sessions_account_idx ON login_sessions (account_id);
