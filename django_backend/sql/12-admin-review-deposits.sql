-- Admin-validated shared deposits: user txid is optional / any
-- format and the deposit waits in verification_status=
-- 'admin_review' until an admin verifies a real paying txid.
-- tx_reference must therefore allow blank. Idempotent.
ALTER TABLE manual_deposits
    ALTER COLUMN tx_reference SET DEFAULT '',
    ALTER COLUMN tx_reference DROP NOT NULL;
