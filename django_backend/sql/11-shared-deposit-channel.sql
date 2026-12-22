-- Shared-address deposit mode: record how each deposit's address
-- was resolved ('per_user' unique address vs 'shared' platform
-- address with verified paste-txid). Idempotent.
ALTER TABLE manual_deposits
    ADD COLUMN IF NOT EXISTS channel VARCHAR(20) NOT NULL
    DEFAULT 'per_user';
