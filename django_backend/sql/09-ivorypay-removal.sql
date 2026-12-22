-- 09-ivorypay-removal.sql
-- Audit v2 M1/H9: complete the payment-provider removal and catch up
-- unmanaged-table columns the models select. Idempotent; safe to
-- re-run. Apply AFTER `manage.py migrate` and after 08.
--
-- Decision: provider/VIP-subscription TABLES are retained, orphaned,
-- not dropped. They may hold historical payment records; destroying
-- them in a deploy migration would be irreversible. Django state no
-- longer knows the models (payments migration 0006, state-only).
-- After exporting/backing up anything you need for accounting, an
-- operator may drop them manually with the commented block at the end.

-- Orders idempotency column (Order.client_order_id).
ALTER TABLE orders ADD COLUMN IF NOT EXISTS client_order_id VARCHAR(255);
CREATE INDEX IF NOT EXISTS idx_orders_client_order_id
    ON orders(user_id, client_order_id);

-- Users web3 columns (GoalignAccount) for very old installs.
ALTER TABLE users ADD COLUMN IF NOT EXISTS web3_eth_address VARCHAR(255);
ALTER TABLE users ADD COLUMN IF NOT EXISTS web3_sol_address VARCHAR(255);

-- Withdrawal payout columns + nullable crypto destination (formerly
-- sql/05, now part of 02 for fresh installs; ensured here for
-- existing databases that never applied 05).
ALTER TABLE withdrawal_requests
    ADD COLUMN IF NOT EXISTS payout_method VARCHAR(30) NOT NULL DEFAULT 'crypto',
    ADD COLUMN IF NOT EXISTS fiat_currency VARCHAR(10),
    ADD COLUMN IF NOT EXISTS account_number VARCHAR(64),
    ADD COLUMN IF NOT EXISTS bank_code VARCHAR(32),
    ADD COLUMN IF NOT EXISTS account_name VARCHAR(255);
ALTER TABLE withdrawal_requests ALTER COLUMN address DROP NOT NULL;
ALTER TABLE withdrawal_requests ALTER COLUMN network DROP NOT NULL;

-- Widen withdrawal status check to include 'failed'.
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
        EXECUTE format(
            'ALTER TABLE withdrawal_requests DROP CONSTRAINT %I', con_name);
    END IF;
    ALTER TABLE withdrawal_requests
        ADD CONSTRAINT withdrawal_requests_status_check
        CHECK (status IN ('pending', 'processing', 'completed',
                          'rejected', 'failed'));
EXCEPTION WHEN duplicate_object THEN
    NULL;
END $$;

-- OPTIONAL manual cleanup (run only after export/backup, by hand):
-- DROP TABLE IF EXISTS ivorypay_payments;
-- DROP TABLE IF EXISTS ivorypay_webhook_events;
-- DROP TABLE IF EXISTS ivorypay_permanent_addresses;
-- DROP TABLE IF EXISTS vip_plans;
-- DROP TABLE IF EXISTS vip_subscriptions;
