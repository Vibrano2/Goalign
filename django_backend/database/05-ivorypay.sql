-- DEPRECATED (audit M1): do NOT apply on fresh installs. The columns
-- below are now created by 02 and ensured by 09-ivorypay-removal.sql;
-- the payment provider was removed. Kept for history only.
-- =============================================================================
-- GOALIGN IVORYPAY (IVB) MIGRATION
-- Existing databases only: adds fiat/mobile-money payout destination
-- columns to withdrawal_requests and allows the 'failed' status (payout
-- failed at provider, funds refunded). Ivorypay payment tables are
-- Django-managed: run `manage.py migrate` for those.
-- Idempotent; safe to re-run.
-- =============================================================================

ALTER TABLE withdrawal_requests
    ADD COLUMN IF NOT EXISTS payout_method VARCHAR(30) NOT NULL DEFAULT 'crypto',
    ADD COLUMN IF NOT EXISTS fiat_currency VARCHAR(10),
    ADD COLUMN IF NOT EXISTS account_number VARCHAR(64),
    ADD COLUMN IF NOT EXISTS bank_code VARCHAR(32),
    ADD COLUMN IF NOT EXISTS account_name VARCHAR(255);

-- Fiat/mobile-money withdrawals have no crypto address/network.
ALTER TABLE withdrawal_requests ALTER COLUMN address DROP NOT NULL;
ALTER TABLE withdrawal_requests ALTER COLUMN network DROP NOT NULL;

-- Widen the status check to include 'failed'.
DO $$
DECLARE
    con_name TEXT;
BEGIN
    SELECT conname INTO con_name
    FROM pg_constraint
    WHERE conrelid = 'withdrawal_requests'::regclass
      AND contype = 'c'
      AND pg_get_constraintdef(oid) LIKE '%status%';
    IF con_name IS NOT NULL THEN
        EXECUTE format('ALTER TABLE withdrawal_requests DROP CONSTRAINT %I', con_name);
    END IF;
    ALTER TABLE withdrawal_requests
        ADD CONSTRAINT withdrawal_requests_status_check
        CHECK (status IN ('pending', 'processing', 'completed', 'rejected', 'failed'));
EXCEPTION WHEN duplicate_object THEN
    NULL;
END $$;
