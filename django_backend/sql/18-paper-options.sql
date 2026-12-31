-- Paper options trading (paper USDT only, never real balances).
-- Mirror of trading migration 0001_paper_options.
CREATE TABLE IF NOT EXISTS paper_option_accounts (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL UNIQUE,
    balance NUMERIC(30,8) NOT NULL DEFAULT 100000,
    reset_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS paper_option_positions (
    id BIGSERIAL PRIMARY KEY,
    account_id BIGINT NOT NULL REFERENCES paper_option_accounts(id) ON DELETE CASCADE,
    symbol VARCHAR(20) NOT NULL,
    underlying VARCHAR(10) NOT NULL,
    option_type VARCHAR(10) NOT NULL,
    instrument VARCHAR(100) NOT NULL,
    strike NUMERIC(30,8) NOT NULL,
    expiry TIMESTAMPTZ NOT NULL,
    quantity NUMERIC(30,8) NOT NULL,
    entry_price NUMERIC(30,8) NOT NULL,
    premium NUMERIC(30,8) NOT NULL,
    entry_fee NUMERIC(30,8) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'open',
    exit_price NUMERIC(30,8),
    exit_fee NUMERIC(30,8) NOT NULL DEFAULT 0,
    realized_pnl NUMERIC(30,8),
    settlement_underlying_price NUMERIC(30,8),
    source VARCHAR(20) NOT NULL DEFAULT '',
    buy_idempotency_key VARCHAR(128) NOT NULL,
    close_idempotency_key VARCHAR(128),
    opened_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at TIMESTAMPTZ,
    CONSTRAINT uniq_paper_buy_idem UNIQUE (account_id, buy_idempotency_key)
);
CREATE INDEX IF NOT EXISTS paper_pos_account_status_idx
    ON paper_option_positions (account_id, status);
CREATE INDEX IF NOT EXISTS paper_pos_status_expiry_idx
    ON paper_option_positions (status, expiry);
CREATE TABLE IF NOT EXISTS paper_option_ledger (
    id BIGSERIAL PRIMARY KEY,
    account_id BIGINT NOT NULL REFERENCES paper_option_accounts(id) ON DELETE CASCADE,
    position_id BIGINT REFERENCES paper_option_positions(id) ON DELETE SET NULL,
    entry_type VARCHAR(30) NOT NULL,
    amount NUMERIC(30,8) NOT NULL,
    balance_after NUMERIC(30,8) NOT NULL,
    description VARCHAR(255) NOT NULL,
    idempotency_key VARCHAR(128),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uniq_paper_ledger_idem
        UNIQUE (account_id, entry_type, idempotency_key)
);
CREATE INDEX IF NOT EXISTS paper_ledger_account_created_idx
    ON paper_option_ledger (account_id, created_at DESC);
