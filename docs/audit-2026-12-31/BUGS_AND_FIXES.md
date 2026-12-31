# Bugs and Fixes
Goaling master audit, 2026-12-31. Repo HEAD abf1fe6, local fixes uncommitted, Render prep excluded. USA-first, brand palette #03045E #0077B6 #00B4D8 #90E0EF #CAF0F8.

## Fixed locally with tests (30 new backend tests, 24 fail+1 error before, 30/30 after; full backend 272 OK; frontend 17/17)
Backend: XSS escapejs; prod settings default; NUM_PROXIES; admin fund cap/reason/idempotency/self-block; failed-deposit no-txid 409; step-up fail-closed + Django-admin TOTP withdrawal/P2P/deposit approve+reject; rejected-deposit output un-burn + migration 0011 + sql/16 (not applied); ledger double-reversal guard; CSV sanitize; redirect validation; dashboard gate; account admin hardening; KYC validation; wallet transfer whitelist/8dp/idempotency/audit; safe-password validators+lock.
Frontend (36 paths): fake claims removed About/Help/Footer/Earn/Invest/Copy/KYC/P2P; legal routes /aml /risk /cookies /refund /account-deletion honest draft; register consent+18+; dead controls fixed; SEO meta/OG/canonical/robots/sitemap/titles; unused fonts/CDN removed; contrast accent-on-white to #0077B6; labels/autocomplete/aria; orphans deleted.
## Outstanding bugs
Withdrawal payout not verified on-chain; shared-address claim front-running; ledger lock/unlock off-ledger, system accounts nominal, no reconciliation; fake 0.2BTC account 4 unreversed; VIP same-key race 500; withdrawal idempotency per-click; P2P ads ungated display; soft-404 catch-all; copy-trading orphan route; Goalign/Goaling naming inconsistency.
