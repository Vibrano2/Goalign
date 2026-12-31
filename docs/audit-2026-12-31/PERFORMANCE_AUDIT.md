# Performance Audit
Goaling master audit, 2026-12-31. Repo HEAD abf1fe6, local fixes uncommitted, Render prep excluded. USA-first, brand palette #03045E #0077B6 #00B4D8 #90E0EF #CAF0F8.

## Measurements
Bundle 1 JS chunk 899-921KB (262KB gzip) + CSS 80KB, zero code-splitting. API 72 endpoints. Backend tests 272 OK 218s local. Frontend 17/17, build pass.
## Findings
- P1 no shared cache: throttles/market/options/widgets per-process.
- P1 no backup/monitoring/logging runbook, shallow health, cron not in deploy config.
- P2 admin dashboard ~20-70 queries uncached, all accounts created_at in memory.
- P2 unbounded lists/exports (P2P ads, positions, stakes, withdrawal history, CSV full-table).
- P2 index gaps composites orders/positions/p2p/ledger/withdrawals; schema triplicated sql mirrors drift; no CONN_MAX_AGE; KYC base64 in Postgres; sync explorer HTTP in request path; nginx no gzip/headers; Docker root/no dockerignore.
- P3 6 unused heavy deps (ethers/solana/alchemy/bs58/sumsub), no CI.
- Fixed locally: unused fonts/FontAwesome removed, orphan files deleted. Code-splitting, shared cache, indexes NOT done (migration/hosting decisions).
- Load test: NOT VERIFIED (no staging). Core Web Vitals live: NOT VERIFIED.
