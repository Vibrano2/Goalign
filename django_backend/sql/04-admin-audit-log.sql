-- Admin audit log fields (actor/target Goalign account ids, IP, user-agent).
--
-- `audit_logs` is a Django-managed table: the canonical deploy step is
-- Django migration audit.0002_admin_audit_log_fields. This file is the
-- SQL-managed equivalent for installs that apply schema by hand, and is
-- idempotent, so it is also safe to run AFTER the migration (it then
-- no-ops). Do not run it before the migration on a Django-managed
-- database, or the migration will fail on duplicate columns.

CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGSERIAL PRIMARY KEY,
    actor_id INTEGER, -- FK to auth_user is created by Django migration audit.0001
    action VARCHAR(128) NOT NULL,
    target_type VARCHAR(128) NOT NULL,
    target_identifier VARCHAR(255) NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    request_id VARCHAR(64),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);

ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS actor_account_id BIGINT;
ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS target_account_id BIGINT;
ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS ip_address INET;
ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS user_agent VARCHAR(512) NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS audit_logs_action_idx ON audit_logs(action);
CREATE INDEX IF NOT EXISTS audit_logs_timestamp_idx ON audit_logs(timestamp);
CREATE INDEX IF NOT EXISTS audit_logs_actor_account_id_idx ON audit_logs(actor_account_id);
CREATE INDEX IF NOT EXISTS audit_logs_target_account_id_idx ON audit_logs(target_account_id);
CREATE INDEX IF NOT EXISTS audit_action_ts_idx ON audit_logs(action, timestamp DESC);
CREATE INDEX IF NOT EXISTS audit_target_ts_idx ON audit_logs(target_account_id, timestamp DESC);
