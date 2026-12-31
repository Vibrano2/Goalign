-- Referral rewards (2026-12-31): 10% of a referred user's VIP
-- package price paid to the referrer in USDT spot, one row per
-- activation, reversed (never deleted) on package refund.
-- Mirror of authentication migration 0008_referral_rewards.
CREATE TABLE IF NOT EXISTS referral_rewards (
    id BIGSERIAL PRIMARY KEY,
    activation_id BIGINT NOT NULL UNIQUE,
    referrer_id INTEGER NOT NULL,
    referred_id INTEGER NOT NULL,
    amount_usdt NUMERIC(30,8) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'paid',
    ledger_reference VARCHAR(255) NOT NULL DEFAULT '',
    reversal_reference VARCHAR(255) NOT NULL DEFAULT '',
    reversal_reason VARCHAR(255) NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    reversed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS referral_rewards_referrer_idx
    ON referral_rewards (referrer_id, created_at DESC);
