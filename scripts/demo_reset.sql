-- Demo reset, run by `make demo-reset` (docs/presentation/m5_demo_checklist.md). The Makefile wraps this file
-- in one transaction: `BEGIN; SET LOCAL demo_reset.families = '<FAMILY or empty>';` before it, and
-- `ROLLBACK;` (the default, a dry run) or `COMMIT;` (CONFIRM=1) after it.
--
-- What it deletes, and nothing else:
--   1. the synthetic seed families (all three, or FAMILY=...): every row, so the collector and
--      processor can re-ingest them from data/synthetic and the recorded model outputs;
--   2. test accounts: secprobe-* e-mails and the reserved example domains (RFC 2606), which no
--      real person can own, with their logins;
--   3. public "Probe" families, only if they hold no media or memories and every member is a test account.
-- Pilot, team, generated and private families are never selected. Anything that does not fit
-- these rules raises an error, which aborts the whole transaction.

CREATE TEMP TABLE reset_families ON COMMIT DROP AS
SELECT unnest(string_to_array(coalesce(nullif(current_setting('demo_reset.families', true), ''),
                                       'fam-okafor,fam-russo,fam-marsh'), ',')) AS id,
       'seed: re-ingested' AS why;

CREATE TEMP TABLE reset_accounts ON COMMIT DROP AS
SELECT id, email FROM accounts
WHERE email LIKE 'secprobe-%'
   OR split_part(email, '@', 2) IN ('example.org', 'example.com', 'example.net');

INSERT INTO reset_families
SELECT f.id, 'probe: deleted' FROM families f
WHERE (f.name ~* '^\s*probe\M' OR f.id ~* 'probe')
  AND NOT f.is_private
  AND f.id NOT IN ('fam-okafor', 'fam-russo', 'fam-marsh');

DO $$
DECLARE
    bad text;
BEGIN
    SELECT string_agg(id, ', ') INTO bad FROM reset_families
    WHERE why LIKE 'seed%' AND id NOT IN ('fam-okafor', 'fam-russo', 'fam-marsh');
    IF bad IS NOT NULL THEN
        RAISE EXCEPTION 'demo-reset: not a seed family: % (FAMILY takes fam-okafor, fam-russo, fam-marsh)', bad;
    END IF;

    SELECT string_agg(DISTINCT family_id || ' has ' || source || ' media', ', ') INTO bad
    FROM media_items
    WHERE family_id IN (SELECT id FROM reset_families) AND source NOT IN ('synthetic', 'upload');
    IF bad IS NOT NULL THEN
        RAISE EXCEPTION 'demo-reset: refusing, % (only synthetic data and app uploads expected)', bad;
    END IF;

    SELECT string_agg(id, ', ') INTO bad FROM families
    WHERE is_private AND id IN (SELECT id FROM reset_families WHERE why LIKE 'seed%');
    IF bad IS NOT NULL THEN
        RAISE EXCEPTION 'demo-reset: refusing, % is private, not a seed family', bad;
    END IF;

    SELECT string_agg(r.id, ', ') INTO bad FROM reset_families r
    WHERE r.why LIKE 'probe%'
      AND (EXISTS (SELECT 1 FROM media_items m WHERE m.family_id = r.id)
           OR EXISTS (SELECT 1 FROM memory_events e WHERE e.family_id = r.id)
           OR EXISTS (SELECT 1 FROM family_members fm WHERE fm.family_id = r.id
                        AND fm.account_id NOT IN (SELECT id FROM reset_accounts)));
    IF bad IS NOT NULL THEN
        RAISE EXCEPTION 'demo-reset: refusing, probe-named family % has memories, media or a real member', bad;
    END IF;

    -- The re-ingest runs the processor's batch, which takes every pending upload in the database.
    SELECT string_agg(DISTINCT family_id, ', ') INTO bad FROM media_items
    WHERE status IN ('pending', 'processing')
      AND family_id NOT IN (SELECT id FROM reset_families)
      AND family_id NOT IN ('fam-okafor', 'fam-russo', 'fam-marsh');
    IF bad IS NOT NULL THEN
        RAISE EXCEPTION 'demo-reset: refusing, uploads still pending in %; wait for them to finish', bad;
    END IF;
END $$;

SELECT r.why AS families_to_delete, r.id AS family, f.name,
       (SELECT count(*) FROM memory_events x WHERE x.family_id = r.id) AS memories,
       (SELECT count(*) FROM media_items x WHERE x.family_id = r.id) AS media,
       (SELECT count(*) FROM media_items x WHERE x.family_id = r.id AND x.source = 'upload') AS app_uploads,
       (SELECT count(*) FROM people x WHERE x.family_id = r.id AND x.needs_confirmation) AS unconfirmed_people,
       (SELECT count(*) FROM fact_reviews x WHERE x.family_id = r.id) AS reviews,
       (SELECT count(*) FROM sessions x WHERE x.family_id = r.id) AS sessions,
       (SELECT count(*) FROM chat_messages x WHERE x.family_id = r.id) AS chat_messages
FROM reset_families r JOIN families f ON f.id = r.id
ORDER BY r.why DESC, r.id;

SELECT family_id AS app_uploads_to_delete, kind, family_notes->>'uploader_name' AS uploader,
       left(coalesce(family_notes->>'caption', family_notes->>'notes'), 50) AS caption, created_at
FROM media_items
WHERE family_id IN (SELECT id FROM reset_families) AND source = 'upload'
ORDER BY family_id, created_at;

SELECT a.email AS test_accounts_to_delete, (SELECT count(*) FROM family_members m WHERE m.account_id = a.id) AS families
FROM reset_accounts a ORDER BY a.email;

DELETE FROM families WHERE id IN (SELECT id FROM reset_families);
DELETE FROM login_failures
WHERE email LIKE 'secprobe-%'
   OR split_part(email, '@', 2) IN ('example.org', 'example.com', 'example.net');
DELETE FROM accounts WHERE id IN (SELECT id FROM reset_accounts);
