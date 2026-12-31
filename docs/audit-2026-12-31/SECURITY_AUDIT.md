# Security Audit
Goaling master audit, 2026-12-31. Repo HEAD abf1fe6, local fixes uncommitted, Render prep excluded. USA-first, brand palette #03045E #0077B6 #00B4D8 #90E0EF #CAF0F8.

## Fixed locally (tested)
- P1 stored XSS superadmin inline confirm user data: escapejs 37 occurrences, 5 templates.
- P1 anon throttle XFF spoof: DRF NUM_PROXIES default 0 env-configurable.
- P1/P2 dev-settings default wsgi/asgi/Docker: production default.
- P2 staff-only dashboard data leak: gated. Account admin password_hash excluded, email readonly.
- P2 KYC no validation/fake defaults/plaintext doc: validated name/DOB 18+/address/image MIME+magic+5MB, verified resubmit blocked. Encryption/object storage still outstanding.
- P3 CSV formula injection sanitized; admin next redirect host-validated; safe-password validators min8 + row-locked attempts.
## Outstanding
- P1 historical secrets git history: server/.env DATABASE_URL (rotate/revoke), client/.env Firebase/Alchemy/Bybit names. Values never reproduced. BLOCKED owner rotation.
- P1 shared-email admin/superadmin identity conflation: needs distinct mailbox + unique email constraint. BLOCKED owner.
- P1 single-admin mint mitigated (fund cap/reason/idempotency/self-block, failed-deposit no-txid blocked) but admin_review no-txid approval + no maker-checker + optional admin TOTP remain owner model. Launch blocker real funds.
- P2 per-process LocMem throttles/cache (no shared cache), money endpoints unthrottled, options chain unauth amplification, TOTP plaintext at rest + replay window, refresh reuse-family revocation absent, access token survives revoke 30min, duplicate password_hash column, CSP absent, explorer env URL allowlist/redirect key leak residual.
- Good: JWT rotation/blacklist, OTP destination limit 3/hr, no IDOR found, CSRF sound, prod fail-closed settings, audit log append-only ORM.
