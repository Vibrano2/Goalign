-- Temporary owner decision: admin may approve a deposit in
-- admin review without a transaction ID, crediting the
-- admin-entered amount (verification_status='admin_approved',
-- audit action MANUAL_DEPOSIT_ADMIN_APPROVED_NO_TXID).
-- verification_status has no DB check constraint, so no DDL is
-- required; this file documents the change. Idempotent no-op.
SELECT 1;
