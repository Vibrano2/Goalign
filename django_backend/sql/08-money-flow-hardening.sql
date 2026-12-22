-- 08-money-flow-hardening.sql
-- Audit v2 C2/C3/H4/H5/H6/H7/M2/M3/M4 schema support. Idempotent;
-- safe to re-run. Apply AFTER 07. Mirrors payments migration 0005
-- plus columns on the unmanaged stakes/p2p_orders tables (which
-- Django migrations cannot alter) and the withdrawal txid index.
--
-- Manual deposits: no on-chain verification exists; the controls are
-- tx_reference_normalized uniqueness (one transfer claimed at most
-- once, any account) + admin-entered verified_amount. Existing
-- duplicate references: earliest claim keeps the normalized value,
-- later duplicates stay NULL (visible for review, and no new claim
-- of that reference can be submitted).

CREATE TABLE IF NOT EXISTS manual_deposits (
    id uuid PRIMARY KEY,
    account_id integer NOT NULL,
    asset varchar(20) NOT NULL DEFAULT 'USDT',
    network varchar(50) NOT NULL DEFAULT 'TRC20',
    amount numeric(30, 8) NOT NULL,
    verified_amount numeric(30, 8) NULL,
    tx_reference varchar(255) NOT NULL,
    tx_reference_normalized varchar(255) NULL,
    destination_address varchar(255) NOT NULL DEFAULT '',
    proof_note text NOT NULL DEFAULT '',
    status varchar(20) NOT NULL DEFAULT 'pending',
    admin_note text NOT NULL DEFAULT '',
    reviewed_by varchar(255) NOT NULL DEFAULT '',
    reviewed_at timestamptz NULL,
    credited boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE manual_deposits
    ADD COLUMN IF NOT EXISTS verified_amount numeric(30, 8) NULL,
    ADD COLUMN IF NOT EXISTS tx_reference_normalized varchar(255) NULL,
    ADD COLUMN IF NOT EXISTS destination_address varchar(255) NOT NULL DEFAULT '';

-- Backfill normalized references (hex hashes: lowercase, strip 0x;
-- anything else verbatim minus whitespace), earliest claim wins.
WITH normalized AS (
    SELECT id,
           CASE
               WHEN tx_reference ~* '^(0x)?[0-9a-f]{64}$'
                   THEN lower(regexp_replace(tx_reference, '^0x', '', 'i'))
               ELSE regexp_replace(tx_reference, '\s+', '', 'g')
           END AS norm,
           ROW_NUMBER() OVER (
               PARTITION BY CASE
                   WHEN tx_reference ~* '^(0x)?[0-9a-f]{64}$'
                       THEN lower(regexp_replace(tx_reference, '^0x', '', 'i'))
                   ELSE regexp_replace(tx_reference, '\s+', '', 'g')
               END
               ORDER BY created_at, id
           ) AS rn
    FROM manual_deposits
    WHERE tx_reference_normalized IS NULL
)
UPDATE manual_deposits d
SET tx_reference_normalized = n.norm
FROM normalized n
WHERE d.id = n.id AND n.rn = 1 AND n.norm <> '';

CREATE UNIQUE INDEX IF NOT EXISTS manual_deposits_tx_ref_norm_uniq
    ON manual_deposits (tx_reference_normalized)
    WHERE tx_reference_normalized IS NOT NULL
      AND tx_reference_normalized <> '';

-- Stakes: product separation + maturity (audit C3). Legacy rows keep
-- product_type '' and redeem through the earn path only, APY capped.
ALTER TABLE stakes
    ADD COLUMN IF NOT EXISTS product_type varchar(30) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS plan_id integer NULL,
    ADD COLUMN IF NOT EXISTS maturity_at timestamptz NULL;

-- P2P escrow flag (audit M2). Legacy orders stay false: admin
-- release/refund refuses to pretend escrow moved for them.
ALTER TABLE p2p_orders
    ADD COLUMN IF NOT EXISTS escrow_locked boolean NOT NULL DEFAULT false;

-- Withdrawal provider txid cannot be reused across withdrawals
-- (audit H7). Partial + case-insensitive; the service layer also
-- normalizes 0x-prefix variants before checking.
CREATE UNIQUE INDEX IF NOT EXISTS withdrawal_requests_provider_txid_uniq
    ON withdrawal_requests (lower(provider_txid))
    WHERE provider_txid IS NOT NULL AND provider_txid <> '';
