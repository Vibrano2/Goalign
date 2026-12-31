-- 17-no-txid-maker-checker.sql
-- Maker-checker state for no-txid deposit approvals, matching
-- payments migration 0012. Idempotent; safe to re-run. Apply
-- after 16. On installs where migrate already reached payments
-- 0012 this is a no-op.

ALTER TABLE manual_deposits
    ADD COLUMN IF NOT EXISTS no_txid_first_approver_id BIGINT,
    ADD COLUMN IF NOT EXISTS no_txid_first_approver_email
        VARCHAR(255) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS no_txid_first_amount NUMERIC(30, 8),
    ADD COLUMN IF NOT EXISTS no_txid_first_reason
        TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS no_txid_first_at TIMESTAMPTZ;
