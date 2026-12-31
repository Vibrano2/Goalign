-- 16-rejected-deposit-unburn.sql
-- Rejected deposits must not burn an on-chain output claim: clear
-- output claims on rejected rows and scope the (network, tx,
-- output) unique index to non-rejected rows, matching payments
-- migration 0011. Idempotent; safe to re-run. Apply after 15. On
-- installs where migrate already reached payments 0011 the
-- constraint already excludes rejected rows and this is a no-op.

UPDATE manual_deposits
SET output_index = NULL, output_indexes = '[]'::jsonb
WHERE status = 'rejected' AND output_index IS NOT NULL;

-- The uniqueness may exist as a table constraint (migrate path) or
-- a plain index (unmanaged path). Only replace it when its
-- definition does not already exclude rejected rows.
DO $$
DECLARE
    existing_def TEXT;
BEGIN
    SELECT pg_get_constraintdef(oid) INTO existing_def
    FROM pg_constraint
    WHERE conrelid = 'manual_deposits'::regclass
      AND conname = 'uniq_deposit_network_tx_output';
    IF existing_def IS NOT NULL THEN
        IF existing_def NOT LIKE '%rejected%' THEN
            ALTER TABLE manual_deposits
                DROP CONSTRAINT uniq_deposit_network_tx_output;
            CREATE UNIQUE INDEX uniq_deposit_network_tx_output
                ON manual_deposits(
                    network, tx_reference_normalized, output_index)
                WHERE output_index IS NOT NULL
                  AND status <> 'rejected';
        END IF;
        RETURN;
    END IF;

    SELECT indexdef INTO existing_def
    FROM pg_indexes
    WHERE tablename = 'manual_deposits'
      AND indexname = 'uniq_deposit_network_tx_output';
    IF existing_def IS NULL THEN
        CREATE UNIQUE INDEX uniq_deposit_network_tx_output
            ON manual_deposits(
                network, tx_reference_normalized, output_index)
            WHERE output_index IS NOT NULL AND status <> 'rejected';
    ELSIF existing_def NOT LIKE '%rejected%' THEN
        DROP INDEX uniq_deposit_network_tx_output;
        CREATE UNIQUE INDEX uniq_deposit_network_tx_output
            ON manual_deposits(
                network, tx_reference_normalized, output_index)
            WHERE output_index IS NOT NULL AND status <> 'rejected';
    END IF;
END $$;
