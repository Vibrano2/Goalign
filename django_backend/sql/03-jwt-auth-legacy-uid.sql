-- JWT auth migration for existing databases.
--
-- The external-provider UID column on `users` is renamed to legacy_uid
-- (kept, nullable, for legacy rows; new JWT accounts leave it NULL).
-- Run AFTER Django migration authentication.0003, which backfills
-- profile->account links from the old column. Idempotent: safe to run
-- on fresh installs (schema.sql already creates legacy_uid) and safe
-- to re-run.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'users' AND column_name = 'firebase_uid'
    ) THEN
        ALTER TABLE users RENAME COLUMN firebase_uid TO legacy_uid;
    END IF;
END $$;

ALTER INDEX IF EXISTS idx_users_firebase_uid RENAME TO idx_users_legacy_uid;
CREATE INDEX IF NOT EXISTS idx_users_legacy_uid ON users(legacy_uid);
