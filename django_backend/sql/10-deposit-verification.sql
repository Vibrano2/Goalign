-- 10-deposit-verification.sql
-- On-chain deposit verification: per-user addresses + verification
-- fields + (network, tx, output) uniqueness. Idempotent; safe to
-- re-run. Apply AFTER `manage.py migrate` (payments 0007) and
-- after 09. On installs where migrate already ran, this is a no-op
-- safety net for the unmanaged-schema deploy path.
--
-- IMPORTANT: after this, deposits fail closed until the operator
-- configures watch-only xpubs (DEPOSIT_XPUB_<NETWORK>) and/or loads
-- deposit_address_pool rows. The legacy shared
-- deposit_address_configs addresses are no longer used for new
-- deposits. No private keys belong in the database or app env.

CREATE TABLE IF NOT EXISTS user_deposit_addresses (
    id BIGSERIAL PRIMARY KEY,
    account_id INTEGER NOT NULL,
    asset VARCHAR(20) NOT NULL,
    network VARCHAR(50) NOT NULL,
    address VARCHAR(255) NOT NULL,
    destination_tag BIGINT,
    source VARCHAR(10) NOT NULL,
    derivation_index BIGINT,
    derivation_path VARCHAR(50) NOT NULL DEFAULT '',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uniq_user_deposit_address_pair
    ON user_deposit_addresses(account_id, asset, network);
CREATE UNIQUE INDEX IF NOT EXISTS uniq_deposit_address_per_pair
    ON user_deposit_addresses(asset, network, address);
CREATE INDEX IF NOT EXISTS user_deposi_network_c9c674_idx
    ON user_deposit_addresses(network, address);

CREATE TABLE IF NOT EXISTS deposit_address_pool (
    id BIGSERIAL PRIMARY KEY,
    asset VARCHAR(20) NOT NULL,
    network VARCHAR(50) NOT NULL,
    address VARCHAR(255) NOT NULL,
    destination_tag BIGINT,
    assigned_account_id INTEGER,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uniq_pool_address_per_pair
    ON deposit_address_pool(asset, network, address);
CREATE INDEX IF NOT EXISTS deposit_add_asset_fa2246_idx
    ON deposit_address_pool(asset, network, assigned_account_id);

ALTER TABLE manual_deposits
    ADD COLUMN IF NOT EXISTS onchain_amount NUMERIC(40,18),
    ADD COLUMN IF NOT EXISTS output_index INTEGER,
    ADD COLUMN IF NOT EXISTS output_indexes JSONB NOT NULL DEFAULT '[]',
    ADD COLUMN IF NOT EXISTS confirmations INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS verification_status VARCHAR(30)
        NOT NULL DEFAULT 'unverified',
    ADD COLUMN IF NOT EXISTS verification_reason TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS verified_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS last_checked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS destination_tag BIGINT;

-- Replace blanket tx-reference uniqueness with per-output
-- uniqueness. Drop any unique constraint/index that covers ONLY
-- tx_reference_normalized.
DO $$
DECLARE
    con_name TEXT;
BEGIN
    FOR con_name IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'manual_deposits'::regclass
          AND contype = 'u'
          AND pg_get_constraintdef(oid) LIKE '%tx_reference_normalized%'
          AND pg_get_constraintdef(oid) NOT LIKE '%output_index%'
    LOOP
        EXECUTE format(
            'ALTER TABLE manual_deposits DROP CONSTRAINT %I', con_name);
    END LOOP;
END $$;
DROP INDEX IF EXISTS manual_deposits_tx_reference_normalized_key;
DROP INDEX IF EXISTS manual_deposits_tx_ref_norm_uniq;
CREATE INDEX IF NOT EXISTS manual_depo_network_7e841e_idx
    ON manual_deposits(network, tx_reference_normalized);
CREATE UNIQUE INDEX IF NOT EXISTS uniq_deposit_network_tx_output
    ON manual_deposits(network, tx_reference_normalized, output_index)
    WHERE output_index IS NOT NULL;
