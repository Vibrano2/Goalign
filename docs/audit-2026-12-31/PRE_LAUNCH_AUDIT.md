# Pre-Launch Audit
Goaling master audit, 2026-12-31. Repo HEAD abf1fe6, local fixes uncommitted, Render prep excluded. USA-first, brand palette #03045E #0077B6 #00B4D8 #90E0EF #CAF0F8.

## Architecture
React 19/Vite SPA (23 main routes + admin host), Django/DRF API (72 endpoints, 144 slash-duplicated paths), Neon Postgres (25 models, 14 unmanaged/SQL-managed), cPanel Passenger + Cloudflare, superadmin Django host separate. Money: double-entry ledger, shared-address deposits (owner temporary), per-user auto-detect built inert (no xpubs/keys), withdrawals admin-completed, VIP USDT purchase. Spot/futures/options-trading/P2P-order/copy/earn/invest mock-gated 503 in prod; options chain display live OKX/Deribit.
## Verdict
NOT READY FOR PRODUCTION for real USA funds. See LAUNCH_READINESS_REPORT.md.
## Counts
Findings deduped: P0 2, P1 18, P2 24, P3 16. Fixed locally: P0 mitigated 1/2, P1 11, P2 12, P3 8. Outstanding blockers below.
