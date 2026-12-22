-- cpanel_full_schema.sql -- GENERATED bundle, do not hand-edit.
-- Regenerate by concatenating (in order): schema.sql,
-- 01-ledger-system.sql, 02-phase1-1-hardening.sql,
-- 03-jwt-auth-legacy-uid.sql, 07-auth-otp-2fa-hardening.sql,
-- 08-money-flow-hardening.sql, 09-ivorypay-removal.sql.
--
-- FRESH INSTALL ORDER (audit H9): run `python manage.py migrate`
-- FIRST (creates Django-managed tables: auth, profile,
-- account_security, audit_logs, manual_deposits,
-- deposit_address_configs, idempotency_keys, token blacklist), THEN
-- apply this file (creates/catches up the unmanaged tables:
-- users, balances, orders, trades, positions, stakes, p2p_*,
-- options_positions, copy_allocations, kyc_applications,
-- ledger_*, withdrawal_requests). Do NOT apply 04/05/06 (managed /
-- deprecated). All statements are idempotent.

-- ==========================================
-- sql/schema.sql
-- ==========================================
-- SQL Schema for Goalign

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    legacy_uid VARCHAR(255) UNIQUE,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255),
    display_name VARCHAR(255),
    vip_level INT DEFAULT 0,
    is_admin BOOLEAN DEFAULT false,
    kyc_status VARCHAR(20) DEFAULT 'unverified',
    web3_eth_address VARCHAR(255),
    web3_sol_address VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS balances (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id) ON DELETE CASCADE,
    asset VARCHAR(20) NOT NULL,
    account_type VARCHAR(50) DEFAULT 'spot', -- 'spot', 'futures', 'earn'
    total DECIMAL(30, 8) DEFAULT 0.00000000,
    available DECIMAL(30, 8) DEFAULT 0.00000000,
    locked DECIMAL(30, 8) DEFAULT 0.00000000,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, asset, account_type)
);

CREATE TABLE IF NOT EXISTS orders (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id) ON DELETE CASCADE,
    symbol VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL, -- 'buy' or 'sell'
    type VARCHAR(20) NOT NULL, -- 'limit' or 'market'
    price DECIMAL(30, 8) NOT NULL,
    amount DECIMAL(30, 8) NOT NULL,
    filled DECIMAL(30, 8) DEFAULT 0.00000000,
    status VARCHAR(20) DEFAULT 'open', -- 'open', 'closed', 'canceled'
    client_order_id VARCHAR(255), -- idempotency key (Order.client_order_id)
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS trades (
    id SERIAL PRIMARY KEY,
    order_id INT REFERENCES orders(id) ON DELETE SET NULL,
    user_id INT REFERENCES users(id) ON DELETE CASCADE,
    symbol VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL,
    price DECIMAL(30, 8) NOT NULL,
    amount DECIMAL(30, 8) NOT NULL,
    fee DECIMAL(30, 8) DEFAULT 0.00000000,
    fee_asset VARCHAR(20) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for fast querying
CREATE INDEX IF NOT EXISTS idx_users_legacy_uid ON users(legacy_uid);
CREATE INDEX IF NOT EXISTS idx_balances_user_id ON balances(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_user_id ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_client_order_id ON orders(user_id, client_order_id);

CREATE TABLE IF NOT EXISTS positions (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id) ON DELETE CASCADE,
    symbol VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL, -- 'long' or 'short'
    leverage INT NOT NULL,
    margin DECIMAL(30, 8) NOT NULL,
    entry_price DECIMAL(30, 8) NOT NULL,
    size DECIMAL(30, 8) NOT NULL,
    liquidation_price DECIMAL(30, 8) NOT NULL,
    status VARCHAR(20) DEFAULT 'open', -- 'open', 'closed', 'liquidated'
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_positions_user_id ON positions(user_id);
CREATE INDEX IF NOT EXISTS idx_positions_status ON positions(status);

CREATE TABLE IF NOT EXISTS stakes (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id) ON DELETE CASCADE,
    asset VARCHAR(20) NOT NULL,
    amount DECIMAL(30, 8) NOT NULL,
    apy DECIMAL(10, 4) NOT NULL,
    status VARCHAR(20) DEFAULT 'active', -- 'active', 'redeemed'
    product_type VARCHAR(30) NOT NULL DEFAULT '', -- 'earn' | 'invest_pledge' | 'invest_quantify' ('' = legacy)
    plan_id INT,
    maturity_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    redeemed_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX IF NOT EXISTS idx_stakes_user_id ON stakes(user_id);
CREATE INDEX IF NOT EXISTS idx_stakes_status ON stakes(status);

CREATE TABLE IF NOT EXISTS p2p_ads (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id) ON DELETE CASCADE,
    type VARCHAR(10) NOT NULL, -- 'buy' or 'sell'
    asset VARCHAR(20) NOT NULL, -- e.g., 'USDT'
    fiat VARCHAR(10) NOT NULL, -- e.g., 'USD'
    price DECIMAL(30, 8) NOT NULL,
    total_amount DECIMAL(30, 8) NOT NULL,
    available_amount DECIMAL(30, 8) NOT NULL,
    min_limit DECIMAL(30, 8) NOT NULL,
    max_limit DECIMAL(30, 8) NOT NULL,
    payment_methods TEXT[] NOT NULL,
    status VARCHAR(20) DEFAULT 'active', -- 'active', 'closed'
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS p2p_orders (
    id SERIAL PRIMARY KEY,
    ad_id INT REFERENCES p2p_ads(id) ON DELETE CASCADE,
    buyer_id INT REFERENCES users(id) ON DELETE SET NULL,
    seller_id INT REFERENCES users(id) ON DELETE SET NULL,
    asset VARCHAR(20) NOT NULL,
    fiat VARCHAR(10) NOT NULL,
    crypto_amount DECIMAL(30, 8) NOT NULL,
    fiat_amount DECIMAL(30, 8) NOT NULL,
    price DECIMAL(30, 8) NOT NULL,
    status VARCHAR(20) DEFAULT 'pending', -- 'pending', 'paid', 'completed', 'cancelled'
    payment_method VARCHAR(50) NOT NULL,
    escrow_locked BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_p2p_ads_status ON p2p_ads(status);
CREATE INDEX IF NOT EXISTS idx_p2p_orders_ad_id ON p2p_orders(ad_id);
CREATE INDEX IF NOT EXISTS idx_p2p_orders_buyer_id ON p2p_orders(buyer_id);
CREATE INDEX IF NOT EXISTS idx_p2p_orders_seller_id ON p2p_orders(seller_id);

CREATE TABLE IF NOT EXISTS options_positions (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id) ON DELETE CASCADE,
    symbol VARCHAR(20) NOT NULL,
    type VARCHAR(10) NOT NULL, -- 'call' or 'put'
    side VARCHAR(10) NOT NULL, -- 'buy' or 'sell'
    strike_price DECIMAL(30, 8) NOT NULL,
    premium_paid DECIMAL(30, 8) NOT NULL,
    size DECIMAL(30, 8) NOT NULL,
    expiry_date TIMESTAMP WITH TIME ZONE NOT NULL,
    status VARCHAR(20) DEFAULT 'open', -- 'open', 'exercised', 'expired'
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_options_user_id ON options_positions(user_id);

CREATE TABLE IF NOT EXISTS copy_allocations (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id) ON DELETE CASCADE,
    master_name VARCHAR(100) NOT NULL,
    allocated_amount DECIMAL(30, 8) NOT NULL,
    current_value DECIMAL(30, 8) NOT NULL,
    status VARCHAR(20) DEFAULT 'active', -- 'active', 'stopped'
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_copy_allocations_user_id ON copy_allocations(user_id);

CREATE TABLE IF NOT EXISTS kyc_applications (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id) ON DELETE CASCADE UNIQUE,
    full_name VARCHAR(255) NOT NULL,
    date_of_birth DATE NOT NULL,
    address TEXT NOT NULL,
    id_type VARCHAR(50) DEFAULT 'ID Card',
    id_document_base64 TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- ==========================================
-- sql/01-ledger-system.sql
-- ==========================================
-- =============================================================================
-- GOALIGN PHASE 1 MIGRATION — Safe to apply to existing databases
-- Run this ONCE. All statements are idempotent (IF NOT EXISTS / ADD CONSTRAINT
-- checks existence first).
-- =============================================================================

-- 1. Core Ledger Tables
CREATE TABLE IF NOT EXISTS ledger_transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reference_id VARCHAR(255) UNIQUE,           -- Idempotency key
    transaction_type VARCHAR(50) NOT NULL,      -- e.g. MOCK_DEPOSIT, WITHDRAWAL_REQUEST, SPOT_TRADE_SETTLEMENT
    status VARCHAR(20) DEFAULT 'completed',     -- pending | completed | failed | reversed
    description TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ledger_transaction_id UUID NOT NULL REFERENCES ledger_transactions(id) ON DELETE RESTRICT,
    user_id INT REFERENCES users(id) ON DELETE RESTRICT,  -- NULL = system account
    account_type VARCHAR(50) DEFAULT 'spot',               -- spot | futures | system_*
    asset VARCHAR(20) NOT NULL,
    direction VARCHAR(10) NOT NULL CHECK (direction IN ('debit', 'credit')),
    amount DECIMAL(30, 8) NOT NULL CHECK (amount > 0),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Ledger entries are IMMUTABLE: no UPDATE or DELETE allowed.
-- Corrections must be made via reversal entries (new ledger_transaction of type REVERSAL).

-- 2. Indexes
CREATE INDEX IF NOT EXISTS idx_ledger_entries_tx_id   ON ledger_entries(ledger_transaction_id);
CREATE INDEX IF NOT EXISTS idx_ledger_entries_user_id ON ledger_entries(user_id);
CREATE INDEX IF NOT EXISTS idx_ledger_txn_ref_id      ON ledger_transactions(reference_id);
CREATE INDEX IF NOT EXISTS idx_ledger_txn_type        ON ledger_transactions(transaction_type);

-- 3. Add account_type to balances if not present (supports spot vs futures separation)
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_name = 'balances' AND column_name = 'account_type'
  ) THEN
    ALTER TABLE balances ADD COLUMN account_type VARCHAR(50) DEFAULT 'spot';
  END IF;
END $$;

-- 4. Update balances unique constraint to include account_type
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'balances_user_id_asset_account_type_key'
  ) THEN
    ALTER TABLE balances ADD CONSTRAINT balances_user_id_asset_account_type_key
      UNIQUE (user_id, asset, account_type);
  END IF;
END $$;

-- 5. Add updated_at to balances if missing
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_name = 'balances' AND column_name = 'updated_at'
  ) THEN
    ALTER TABLE balances ADD COLUMN updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP;
  END IF;
END $$;

-- 6. Positive balance constraints (protect against accounting bugs)
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_available_positive') THEN
    ALTER TABLE balances ADD CONSTRAINT check_available_positive CHECK (available >= 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_locked_positive') THEN
    ALTER TABLE balances ADD CONSTRAINT check_locked_positive CHECK (locked >= 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_total_positive') THEN
    ALTER TABLE balances ADD CONSTRAINT check_total_positive CHECK (total >= 0);
  END IF;
END $$;

-- 7. Support paper-trading position statuses in the positions table
DO $$
BEGIN
  -- If there is a CHECK constraint on status, we need to update it.
  -- Drop old constraint if it doesn't include paper statuses.
  IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'positions_status_check') THEN
    ALTER TABLE positions DROP CONSTRAINT positions_status_check;
  END IF;
  ALTER TABLE positions ADD CONSTRAINT positions_status_check
    CHECK (status IN ('open', 'closed', 'liquidated', 'open_paper', 'closed_paper'));
END $$;

-- =============================================================================
-- MIGRATION COMPLETE
-- Apply with: psql -U <user> -d <db> -f server/migrations/01-ledger-system.sql
-- =============================================================================

-- ==========================================
-- sql/02-phase1-1-hardening.sql
-- ==========================================
-- =============================================================================
-- GOALIGN PHASE 1.1 MIGRATION
-- Builds on top of 01-ledger-system.sql.
-- Safe to apply incrementally. All statements are idempotent.
-- =============================================================================

-- ─────────────────────────────────────────────────────────────────────────────
-- 1. WITHDRAWAL REQUESTS TABLE
--    Persistent record of every withdrawal request.
--    Status lifecycle: pending -> processing -> completed | rejected
--    "completed" only settable by a real provider callback (Phase 2).
-- ─────────────────────────────────────────────────────────────────────────────
-- 1.5. ORDERS TABLE UPDATES
--    Add client_order_id for idempotency and settlement reference.
-- ─────────────────────────────────────────────────────────────────────────────
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='orders' AND column_name='client_order_id') THEN
    ALTER TABLE orders ADD COLUMN client_order_id VARCHAR(255);
    ALTER TABLE orders ADD CONSTRAINT unique_client_order_id UNIQUE (user_id, client_order_id);
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS withdrawal_requests (
    id SERIAL PRIMARY KEY,
    withdrawal_uuid UUID UNIQUE NOT NULL DEFAULT gen_random_uuid(),
    user_id INT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    asset VARCHAR(20) NOT NULL,
    amount DECIMAL(30, 8) NOT NULL CHECK (amount > 0),
    address TEXT, -- nullable: legacy fiat rows have no crypto address
    network VARCHAR(50),
    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'processing', 'completed', 'rejected', 'failed')),
    -- "completed" requires provider_txid to be set — enforced by the trigger below.
    provider_txid TEXT,                     -- Set only by real provider callback (Phase 2)
    -- Legacy payout fields (historical rows only; new withdrawals are
    -- crypto-only and fiat/mobile-money requests are rejected).
    payout_method VARCHAR(30) NOT NULL DEFAULT 'crypto',
    fiat_currency VARCHAR(10),
    account_number VARCHAR(64),
    bank_code VARCHAR(32),
    account_name VARCHAR(255),
    idempotency_key VARCHAR(255) NOT NULL,  -- Client-supplied, unique per user
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_wd_requests_user_id ON withdrawal_requests(user_id);
CREATE INDEX IF NOT EXISTS idx_wd_requests_status  ON withdrawal_requests(status);

-- Trigger: prevent 'completed' status without a provider_txid
CREATE OR REPLACE FUNCTION check_withdrawal_completion()
RETURNS TRIGGER AS $$
BEGIN
  IF NEW.status = 'completed' AND (NEW.provider_txid IS NULL OR trim(NEW.provider_txid) = '') THEN
    RAISE EXCEPTION 'Cannot mark withdrawal % as completed without a provider_txid', NEW.withdrawal_uuid;
  END IF;
  NEW.updated_at = CURRENT_TIMESTAMP;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_withdrawal_completion ON withdrawal_requests;
CREATE TRIGGER trg_withdrawal_completion
  BEFORE INSERT OR UPDATE ON withdrawal_requests
  FOR EACH ROW EXECUTE FUNCTION check_withdrawal_completion();

-- ─────────────────────────────────────────────────────────────────────────────
-- 2. LEDGER IMMUTABILITY — DATABASE-LEVEL ENFORCEMENT
--    Prevents UPDATE and DELETE on posted ledger entries and transactions.
--    Corrections must use reversal ledger_transactions of type REVERSAL.
-- ─────────────────────────────────────────────────────────────────────────────

CREATE OR REPLACE FUNCTION prevent_ledger_mutation()
RETURNS TRIGGER AS $$
BEGIN
  RAISE EXCEPTION 'Ledger records are immutable. Use a REVERSAL transaction to correct errors. (table: %, operation: %)',
    TG_TABLE_NAME, TG_OP;
END;
$$ LANGUAGE plpgsql;

-- Immutability on ledger_entries
DROP TRIGGER IF EXISTS trg_ledger_entries_immutable ON ledger_entries;
CREATE TRIGGER trg_ledger_entries_immutable
  BEFORE UPDATE OR DELETE ON ledger_entries
  FOR EACH ROW EXECUTE FUNCTION prevent_ledger_mutation();

-- Immutability on ledger_transactions (except status field updates for pending->completed lifecycle)
-- We allow status updates only for the controlled lifecycle (pending -> completed/failed).
-- All other field modifications and DELETEs are blocked.
CREATE OR REPLACE FUNCTION prevent_ledger_transaction_mutation()
RETURNS TRIGGER AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Ledger transactions cannot be deleted. (id: %)', OLD.id;
  END IF;
  -- On UPDATE: only allow the status field to change, and only via a controlled transition
  IF TG_OP = 'UPDATE' THEN
    IF OLD.reference_id IS DISTINCT FROM NEW.reference_id OR
       OLD.transaction_type IS DISTINCT FROM NEW.transaction_type OR
       OLD.description IS DISTINCT FROM NEW.description OR
       OLD.created_at IS DISTINCT FROM NEW.created_at THEN
      RAISE EXCEPTION 'Ledger transaction fields are immutable. Only status may be updated. (id: %)', OLD.id;
    END IF;
    -- Allow only valid status transitions
    IF NEW.status NOT IN ('pending', 'completed', 'failed', 'reversed') THEN
      RAISE EXCEPTION 'Invalid ledger_transaction status: %', NEW.status;
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_ledger_transactions_immutable ON ledger_transactions;
CREATE TRIGGER trg_ledger_transactions_immutable
  BEFORE UPDATE OR DELETE ON ledger_transactions
  FOR EACH ROW EXECUTE FUNCTION prevent_ledger_transaction_mutation();

-- ─────────────────────────────────────────────────────────────────────────────
-- 3. DOUBLE-ENTRY ENFORCEMENT — DATABASE-LEVEL DEFERRED CONSTRAINT
--    After every transaction that inserts ledger_entries,
--    verify SUM(credits) == SUM(debits) per asset per ledger_transaction.
--    This is a DEFERRED constraint trigger (fires at COMMIT time).
-- ─────────────────────────────────────────────────────────────────────────────

CREATE OR REPLACE FUNCTION check_ledger_balance()
RETURNS TRIGGER AS $$
DECLARE
  v_net DECIMAL(30, 8);
  v_asset VARCHAR(20);
BEGIN
  -- For each distinct asset in this transaction, check balance
  FOR v_asset IN
    SELECT DISTINCT asset FROM ledger_entries WHERE ledger_transaction_id = NEW.ledger_transaction_id
  LOOP
    SELECT
      COALESCE(SUM(CASE WHEN direction = 'credit' THEN amount ELSE -amount END), 0)
    INTO v_net
    FROM ledger_entries
    WHERE ledger_transaction_id = NEW.ledger_transaction_id AND asset = v_asset;

    IF ABS(v_net) > 0.00000001 THEN
      RAISE EXCEPTION 'Unbalanced ledger entries for transaction % asset %: net = %',
        NEW.ledger_transaction_id, v_asset, v_net;
    END IF;
  END LOOP;

  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Note: This fires DEFERRED (at COMMIT), so partial entry inserts within one
-- transaction are valid while the transaction is in-progress.
DROP TRIGGER IF EXISTS trg_ledger_balance_check ON ledger_entries;
CREATE CONSTRAINT TRIGGER trg_ledger_balance_check
  AFTER INSERT ON ledger_entries
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION check_ledger_balance();

-- ─────────────────────────────────────────────────────────────────────────────
-- 4. POSITIONS — CLOSE IDEMPOTENCY CONSTRAINT
--    A position can only be closed once. The UNIQUE constraint on
--    ledger_transactions.reference_id ('FUT_CLOSE_<id>') already prevents
--    double-settlement. This index makes concurrent close attempts fail fast.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE UNIQUE INDEX IF NOT EXISTS idx_positions_close_once
  ON positions (id)
  WHERE status IN ('closed', 'closed_paper', 'liquidated');

-- ─────────────────────────────────────────────────────────────────────────────
-- 5. ENSURE POSITIONS CONSTRAINT INCLUDES PAPER STATUSES (from Phase 1)
--    Idempotent version.
-- ─────────────────────────────────────────────────────────────────────────────
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'positions_status_check') THEN
    ALTER TABLE positions DROP CONSTRAINT positions_status_check;
  END IF;
  ALTER TABLE positions ADD CONSTRAINT positions_status_check
    CHECK (status IN ('open', 'closed', 'liquidated', 'open_paper', 'closed_paper'));
END $$;

-- =============================================================================
-- MIGRATION COMPLETE
-- Apply with: psql -U <user> -d <db> -f server/migrations/02-phase1-1-hardening.sql
-- This migration is safe to apply after 01-ledger-system.sql.
-- =============================================================================

-- ==========================================
-- sql/03-jwt-auth-legacy-uid.sql
-- ==========================================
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

-- ==========================================
-- sql/07-auth-otp-2fa-hardening.sql
-- ==========================================
-- 07-auth-otp-2fa-hardening.sql
-- Audit v2 C1/H1/H2/H3/M5/M6: purpose-separated hashed OTPs with
-- per-account attempt limits + resend cooldown, pending TOTP secret
-- for setup/re-setup, per-account TOTP failure lockout.
-- Mirrors authentication migration 0005. Idempotent; safe to re-run.
-- Apply AFTER 06 (and after `migrate` has created account_security,
-- or standalone: the CREATE below covers fresh installs).

CREATE TABLE IF NOT EXISTS account_security (
    id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    account_id integer NOT NULL UNIQUE,
    email_verified boolean NOT NULL DEFAULT false,
    email_verified_at timestamptz NULL,
    totp_secret varchar(64) NOT NULL DEFAULT '',
    totp_enabled boolean NOT NULL DEFAULT false,
    totp_enabled_at timestamptz NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE account_security
    ADD COLUMN IF NOT EXISTS email_verify_otp_hash varchar(64) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS email_verify_otp_expires_at timestamptz NULL,
    ADD COLUMN IF NOT EXISTS email_verify_otp_attempts smallint NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS email_verify_otp_last_sent_at timestamptz NULL,
    ADD COLUMN IF NOT EXISTS password_reset_otp_hash varchar(64) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS password_reset_otp_expires_at timestamptz NULL,
    ADD COLUMN IF NOT EXISTS password_reset_otp_attempts smallint NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS password_reset_otp_last_sent_at timestamptz NULL,
    ADD COLUMN IF NOT EXISTS totp_pending_secret varchar(64) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS totp_failed_attempts smallint NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS totp_locked_until timestamptz NULL;

-- A secret that was set up but never enabled becomes the pending
-- secret; it must not be treated as the active authenticator.
UPDATE account_security
   SET totp_pending_secret = totp_secret, totp_secret = ''
 WHERE totp_enabled = false AND totp_secret <> '' AND totp_pending_secret = '';

-- Drop the old plaintext, purpose-shared OTP columns. Any live codes
-- issued under the old scheme are invalidated.
ALTER TABLE account_security
    DROP COLUMN IF EXISTS email_otp_code,
    DROP COLUMN IF EXISTS email_otp_expires_at;

-- ==========================================
-- sql/08-money-flow-hardening.sql
-- ==========================================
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

-- ==========================================
-- sql/09-ivorypay-removal.sql
-- ==========================================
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
