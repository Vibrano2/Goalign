-- DEPRECATED (audit M1): do NOT apply. VIP subscriptions were removed;
-- vip_plans/vip_subscriptions are orphaned legacy tables (see
-- 09-ivorypay-removal.sql). Kept for history only.
-- =============================================================================
-- GOALIGN VIP SUBSCRIPTIONS (Ivorypay recurring billing)
-- `vip_plans` / `vip_subscriptions` are Django-managed tables: the
-- canonical deploy step is Django migration payments.0002_vip_subscriptions.
-- This file is the SQL-managed equivalent for installs that apply schema
-- by hand, and is idempotent, so it is also safe to run AFTER the
-- migration (it then no-ops). Do not run it before the migration on a
-- Django-managed database, or the migration will fail on existing tables.
-- =============================================================================

CREATE TABLE IF NOT EXISTS vip_plans (
    id BIGSERIAL PRIMARY KEY,
    level SMALLINT NOT NULL CHECK (level >= 0),
    plan_code VARCHAR(64) NOT NULL,
    amount NUMERIC(30, 8) NOT NULL,
    currency VARCHAR(10) NOT NULL,
    interval VARCHAR(20) NOT NULL DEFAULT 'MONTHLY',
    environment VARCHAR(10) NOT NULL DEFAULT 'TEST',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (level, environment)
);

CREATE TABLE IF NOT EXISTS vip_subscriptions (
    id UUID PRIMARY KEY,
    -- Goalign account id (users table is unmanaged; no DB-level FK,
    -- matching the Django model db_constraint=False).
    account_id INTEGER NOT NULL,
    level SMALLINT NOT NULL CHECK (level >= 0),
    plan_code VARCHAR(64) NOT NULL,
    provider_subscription_id VARCHAR(255),
    sub_code VARCHAR(64),
    status VARCHAR(20) NOT NULL DEFAULT 'pending_approval'
        CHECK (status IN ('pending_approval', 'active', 're_approval',
                          'payment_failed', 'cancelled', 'expired',
                          'not_approved')),
    approval_url TEXT,
    current_period_end TIMESTAMPTZ,
    last_invoice_reference VARCHAR(255),
    processed_invoice_keys JSONB NOT NULL DEFAULT '[]'::jsonb,
    failure_reason TEXT,
    provider_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    environment VARCHAR(10) NOT NULL DEFAULT 'TEST',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS vip_subscriptions_account_idx
    ON vip_subscriptions(account_id, created_at DESC);
CREATE INDEX IF NOT EXISTS vip_subscriptions_status_idx
    ON vip_subscriptions(status);
CREATE INDEX IF NOT EXISTS vip_subscriptions_plan_code_idx
    ON vip_subscriptions(plan_code);
CREATE INDEX IF NOT EXISTS vip_subscriptions_sub_code_idx
    ON vip_subscriptions(sub_code);
CREATE INDEX IF NOT EXISTS vip_subscriptions_provider_id_idx
    ON vip_subscriptions(provider_subscription_id);
