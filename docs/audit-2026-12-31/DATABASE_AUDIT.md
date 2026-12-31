# Database Audit
Goaling master audit, 2026-12-31. Repo HEAD abf1fe6, local fixes uncommitted, Render prep excluded. USA-first, brand palette #03045E #0077B6 #00B4D8 #90E0EF #CAF0F8.

25 models, 14 unmanaged, 21 migrations + sql/00-16. Strong: ledger balanced-entry trigger, immutability, unique reference, non-negative CHECKs, deterministic locking, deposit output unique, idempotency uniques.
Weak: schema triplicated/drifting, composite index gaps, no total=available+locked CHECK, lock/unlock off-ledger, system accounts no balance rows, KYC base64 plaintext, TOTP plaintext, duplicate password_hash, shared-email no unique constraint, amount/status CHECKs missing unmanaged tables.
Migration 0011 rejected-deposit un-burn written local, NOT applied. Backup/restore: BLOCKED no runbook/drill verified. RLS: N/A Django app-level authz, DB roles NOT VERIFIED live.
