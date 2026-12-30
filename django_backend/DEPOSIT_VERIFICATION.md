# Deposit verification

Deposits credit **only** after server-side on-chain verification:
the transaction exists, pays the user's unique address (per-user
mode) or the shared platform address (shared mode), and has
**≥ 3 confirmations**. The credited amount is the on-chain
output amount, never the amount the user typed. Temporary
exception (owner decision, until fully ready): admin validation
below may approve without a txid, crediting the admin-entered
amount; with a txid, on-chain verification still applies.

## Per-user addresses — what the operator must configure

No private keys, seeds or mnemonics ever go in app code, DB or env.
Watch-only extended **public** keys only.

| Network | Assets | Address route | Operator config |
|---|---|---|---|
| BTC | BTC | HD (zpub→bc1q, xpub→1…) | `DEPOSIT_XPUB_BTC` |
| LTC | LTC | HD (ltc1 / L…) | `DEPOSIT_XPUB_LTC` |
| DOGE | DOGE | HD (D…) | `DEPOSIT_XPUB_DOGE` |
| ERC20 | ETH, USDT, USDC, PYUSD, LINK, SHIB | HD (one address per user) | `DEPOSIT_XPUB_ERC20` |
| BEP20 | BNB, USDT, USDC | HD | `DEPOSIT_XPUB_BEP20` |
| TRC20 | TRX, USDT | HD | `DEPOSIT_XPUB_TRC20` |
| SOL | SOL, USDT, USDC, PYUSD | Address pool | load `deposit_address_pool` rows |
| XRP | XRP | Address pool (+ optional destination tag) | load pool rows |
| ADA | ADA | Address pool | load pool rows |

- HD derivation index = account id (`m/0/<account_id>` under the
  account-level xpub). Export the account xpub/zpub from your
  wallet (e.g. Sparrow/Electrum "account extended public key").
  Optional `DEPOSIT_ADDRESS_TYPE_<NETWORK>=p2wpkh|p2pkh`.
- Pool: generate addresses in your own wallet, insert **addresses
  only** into `deposit_address_pool (asset, network, address,
  destination_tag)`. Each is assigned to exactly one user; when the
  pool runs dry, deposits for that pair stop (fail closed).
- Channel resolution per pair: (1) per-user route above →
  unique address + auto-detection, txid optional; (2) else an
  active shared `deposit_address_configs` row → shared mode
  (below); (3) else Coming soon. Only pairs with no address at
  all show Coming soon.

## Shared-address mode (admin-validated)

Pairs without a per-user route but with an active shared
`deposit_address_configs` address accept deposits to that one
platform address. Admin validates deposits before they show in
the user's balance/profile:

- User submits asset/network, **Amount** (required), a reference
  label (e.g. School, Investment) and optionally a txid in any
  format — user txid input never blocks submission.
- A well-formed txid that verifies as paying the shared address
  credits automatically at >= 3 confirmations (on-chain amount,
  one claim per (network, tx, output), sweep guards).
- Missing/invalid/not-yet-verifiable txid → deposit waits as
  `verification_status='admin_review'`, not credited, not in any
  balance. History shows "pending admin review" + reference.
  Pending/hourly submission caps + identical-pending guard apply.
- **Admin Approve** requires the actual received amount; the
  txid is OPTIONAL for now (temporary). No txid → the
  admin-entered amount credits atomically,
  `verification_status='admin_approved'`, audit action
  `MANUAL_DEPOSIT_ADMIN_APPROVED_NO_TXID` (admin id, claimed,
  credited, no-txid flag). With a txid → server verifies it
  pays the destination address and credits the on-chain amount
  at >= 3 confirmations; a txid that did not pay never credits.
  Self-approval is blocked; double approval never double-credits.
  TODO(owner): re-require txid when fully ready.
- **Admin Reject** with reason, audit-logged.
- The poller never auto-scans shared addresses and skips
  admin-review rows; it only re-verifies pending claims.
- Deploy: migration 0009 + `sql/12-admin-review-deposits.sql`;
  no-txid approve: migration 0010 + `sql/13-admin-approved-no-txid.sql`.

**Claim-race risk:** anyone who learns a real deposit txid to
the shared address can submit it first and be credited; the
actual sender's later claim is rejected as already claimed.
This is inherent to shared addresses. Configuring xpubs/pool
(per-user mode) removes it and always takes precedence.

You sweep deposit addresses to cold storage yourself with the
wallet that holds the keys; the app can never spend.

## Verifier endpoints (env-overridable, testnet for staging)

| Network | Default | Override |
|---|---|---|
| BTC | `https://mempool.space/api` | `DEPOSIT_API_URL_BTC` (testnet: `https://mempool.space/testnet/api` + tpub/vpub) |
| LTC/DOGE | BlockCypher | `DEPOSIT_API_URL_LTC` / `_DOGE` |
| ERC20 | publicnode RPC | `DEPOSIT_RPC_URL_ERC20` |
| BEP20 | Binance dataseed RPC | `DEPOSIT_RPC_URL_BEP20` |
| TRC20 | TronGrid | `DEPOSIT_API_URL_TRC20`, optional `DEPOSIT_TRONGRID_API_KEY` (alias `DEPOSIT_TRON_API_KEY`) |
| ETH native history | Routescan Etherscan-compatible API | `DEPOSIT_ROUTESCAN_API_KEY` enables; `DEPOSIT_ROUTESCAN_API_URL` override. Free tier attribution: Powered by Routescan.io APIs (shown in superadmin deposits queue) |
| BNB native history | NodeReal / BSCTrace `nr_getAssetTransfers` | `DEPOSIT_NODEREAL_API_KEY` enables; `DEPOSIT_NODEREAL_API_URL` base override (key appended as path) |
| SOL | Solana mainnet RPC | `DEPOSIT_RPC_URL_SOL` (devnet for staging) |
| XRP | xrplcluster | `DEPOSIT_RPC_URL_XRP` |
| ADA | Koios | `DEPOSIT_API_URL_ADA` |

Other knobs: `DEPOSIT_REQUIRED_CONFIRMATIONS` (3),
`DEPOSIT_VERIFY_TIMEOUT_SECONDS` (10),
`DEPOSIT_VERIFY_GRACE_HOURS` (72 — unverifiable submissions are
marked failed after this; API-down deposits stay pending meanwhile),
`DEPOSIT_EXPLORER_MIN_INTERVAL_SECONDS` (per-provider call spacing
for free-tier rate limits; HTTP 429 is transient and retried by
the next poller run). Explorer configured/enabled status (never
key values) is shown in the superadmin deposits queue.

Token deposits only count transfers of the exact known contract /
mint (see `EVM_TOKENS` / `SOLANA_MINTS` / `TRON_USDT_CONTRACT` in
`apps/payments/verification.py`); look-alike tokens fail.

## Operations

- Poller (cron, every ~2 min):
  `python manage.py verify_pending_deposits`
- Read-only audit of past deposits + related withdrawals:
  `python manage.py audit_deposit_verification [--json]`
  (never changes balances; review before any manual correction)
- Deploy: `manage.py migrate` (payments 0007, 0008), then
  `sql/10-deposit-verification.sql` +
  `sql/11-shared-deposit-channel.sql`, set xpub env / load pool
  (or shared configs), restart, add the poller cron.

## Auto-detection (users never type a txid)

The poller scans every assigned per-user address for incoming
transfers and creates the deposit record itself; the candidate tx
then goes through the same verification/crediting flow above
(pending until ≥ 3 confirmations, on-chain amount only,
fail-closed, idempotent — rescanning never duplicates or
double-credits). The txid field in the UI is optional/advanced
("paste to speed up detection"); amount is optional and ignored
for crediting.

| Pair | Auto-detect source |
|---|---|
| BTC | Esplora `GET /address/<addr>/txs` |
| LTC, DOGE | BlockCypher `GET /addrs/<addr>` txrefs |
| USDT/USDC/PYUSD/LINK/SHIB (ERC20), USDT/USDC (BEP20) | `eth_getLogs` Transfer events to the address over a recent block window (`DEPOSIT_SCAN_BLOCKS_ERC20`=10000, `_BEP20`=30000) |
| TRX, USDT (TRC20) | TronGrid account transactions / TRC20 transfers |
| SOL, USDT/USDC/PYUSD (SOL) | `getSignaturesForAddress` (owner + token accounts) |
| XRP | `account_tx`, filtered by destination + tag |
| ADA | Koios `address_txs` |
| ETH (ERC20) | Routescan `txlist` + `txlistinternal` when `DEPOSIT_ROUTESCAN_API_KEY` is set; **fallback only without it** (legacy `DEPOSIT_EXPLORER_API_URL_ERC20` also works) |
| BNB (BEP20) | NodeReal `nr_getAssetTransfers` external+internal, recent 100,000 blocks, when `DEPOSIT_NODEREAL_API_KEY` is set; **fallback only without it** (legacy `DEPOSIT_EXPLORER_API_URL_BEP20` also works) |

Notes / cost bounds:

- Operator sweeps (txs spending *from* a deposit address) are
  ignored by scanners and rejected by verifiers, so sweep change
  can never credit as a new deposit.
- Each run scans at most 500 assigned addresses × 25 recent txs
  (`--scan-address-limit` / `--scan-tx-limit`); already-known txs
  are skipped without an API verify call. API errors skip that
  address until the next run and never credit.
- Cron: every ~2 minutes is plenty (confirmation-bound anyway):
  `*/2 * * * * cd /path/to/django_backend && python manage.py verify_pending_deposits`
  (scans first, then re-verifies pending; `--no-scan` for
  verify-only). Keep downtime shorter than the EVM scan window,
  or older token deposits need the paste-txid fallback.
- A deposit that arrives before its address row exists, or older
  than the scan window/limit, is still claimable via the optional
  paste-txid path.
