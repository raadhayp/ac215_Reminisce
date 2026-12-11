-- Milestone 5, accounts and private families. Idempotent: runs after init.sql and the m4
-- migrations on a fresh database, and on an existing one (Cloud SQL) without touching data.
--
-- A demo family (is_private false: the seed and synthetic families the collector loads) can be
-- read by anyone, and the cloud demo refuses writes to it. A private family (created by an
-- account) can be read and written only by its members (api-service deps.py). Privacy is a
-- column, not "has members", so a family never turns public when its last member goes.
ALTER TABLE families ADD COLUMN IF NOT EXISTS is_private boolean NOT NULL DEFAULT false;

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

-- Failed logins per e-mail, for throttling password guessing (api-service auth.py): after 10
-- failures in 15 minutes that e-mail cannot log in for a while. Cleared on a successful login.
CREATE TABLE IF NOT EXISTS login_failures (
    email      text NOT NULL,
    failed_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS login_failures_email_idx ON login_failures (email, failed_at);
