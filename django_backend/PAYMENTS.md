# Ivorypay Business (IVB) payments

Real deposits/withdrawals via Ivorypay Business (Merchant API), not
On/Off Ramp: funds collect into the business balance and users are
credited internal ledger balances; payouts send from the business
balance. Docs: https://ivorypay.gitbook.io/ivorypay-api-documentation/

## Setup
1. Create an IVB account at https://dashboard.ivorypay.io/register and
   get the TEST secret key (LIVE key only after business activation).
2. Set env: `IVORYPAY_ENABLED=true`, `IVORYPAY_SECRET_KEY=sk_...`,
   `IVORYPAY_ENVIRONMENT=TEST` (or `LIVE`). The key is server-side
   only; never put it in the frontend or commit it.
3. In the IVB dashboard (Settings -> Webhooks) register, per
   environment: `https://<your-api-domain>/api/webhooks/ivorypay`
   Subscribe to collection, payout, and permanent-wallet-deposit events.
4. Confirm enabled collection currencies/routes for the business
   (a globally supported currency is not automatically enabled;
   Wave routes need separate activation).
5. LIVE payouts require the server IP on Ivorypay's IP allow-list.
6. Deploy: `manage.py migrate` (creates ivorypay_* tables) and apply
   `sql/05-ivorypay.sql` to existing databases (withdrawal payout
   destination columns + `failed` status). Fresh docker-compose
   databases get 05 via initdb mounts; migrations still required.

## Flows
- Crypto deposit: `POST /api/wallet/deposit/ivorypay`
  `{method:"crypto", token, network, amount}` (mode API, own UI).
  Permanent repeat-deposit address: `GET /api/wallet/deposit-address`.
- Fiat/mobile-money deposit: quote first
  (`POST /api/wallet/deposit/ivorypay/quote`) showing principal/fee/
  total per the dashboard fee-bearer setting, user confirms, then
  creation submits amount=principal + collectionQuote token.
  Expired/changed quotes require a fresh quote + confirmation.
  Mobile-money approval is on the phone (PIN prompt or manual USSD
  steps); Wave is NOT enabled on live Senegal/Côte d'Ivoire routes
  (docs, 2026-10-26) and is not offered in the UI. Benin XOF networks
  MTN/Moov auto-detect from the phone prefix. Collections need an
  explicit per-business currency grant in TEST and LIVE
  (COLLECTION_CURRENCY_NOT_ENABLED otherwise).
- Crediting: on verified SUCCESS the user is credited
  `settledAmountInCrypto` (net of Ivorypay fees; the crypto
  conversion of merchantNetAmount for fiat) exactly once, for both
  crypto and fiat collections (fiat settles into USDT). If
  `settlementCredit` shows fiat retained in a payout wallet, credit
  is held for manual reconciliation instead of crediting an unbacked
  crypto valuation.
- Withdrawal: user request locks funds (`pending`); admin clicks
  **Pay via Ivorypay** (`POST /api/admin/withdrawals/<id>/pay-ivorypay`)
  which checks quote + business balance first, then sends
  crypto-transfer / fiat-transfer. Webhook success completes with the
  provider txid; failure refunds exactly once. Manual txid approve
  remains as fallback.
- Static virtual accounts (repeat bank deposits) are NOT integrated:
  the NGN route requires BVN/NIN identity numbers we do not collect.
  Follow-up if/when KYC identity data is available.

## Testing without real money
Use the TEST key; simulate fiat collections with
`POST /v1/fiat-transfer/simulate {reference, outcome}` and crypto on
BSC_TESTNET per Ivorypay's test docs. Backend tests mock all HTTP.

## VIP subscriptions
Recurring crypto billing via Ivorypay plans/subscriptions:
- `GET /api/vip/subscription` — current subscription + levels/prices.
- `POST /api/vip/subscribe {level}` — lazily creates/reuses the
  Ivorypay plan for the level, returns `approval_url` (Ivorypay hosted
  wallet-allowance approval). One active-ish subscription per account;
  changing level requires cancelling first (409 otherwise).
- `POST /api/vip/subscription/cancel` — cancels at Ivorypay; VIP stays
  until `current_period_end`.
- `GET /api/vip/subscription/re-approval` — fresh approval URL when
  the mandate needs re-approval.
- Prices are MONTHLY, in `IVORYPAY_VIP_CURRENCY` (default USD),
  configured in `IVORYPAY_VIP_PLANS` (settings) defaulting to the VIP
  package prices (50/500/3000/5000/10000/50000/100000/300000).
  Adjust BEFORE first use: the planCode is created lazily per level
  and stored in `vip_plans`; if the configured amount/currency/
  interval later differs, a NEW Ivorypay plan is created for new
  subscribers (existing subscribers keep their original plan/price).
  The plan currency must be enabled for the business in Ivorypay
  (COLLECTION_CURRENCY_NOT_ENABLED otherwise).
- Webhooks: subscribe to `invoice.create` and `invoice.payment_failed`
  in addition to collection/payout events. `invoice.create` is not
  proof of payment — VIP is granted only after the authenticated
  verify read for the invoice reference returns SUCCESS, deduplicated
  by reference+attemptNumber. Payment failure keeps VIP until the
  period ends.
- Expiry: run `python manage.py expire_vip_subscriptions` daily from
  cron (e.g. `15 3 * * *`). It downgrades subscription-backed VIP
  after `current_period_end` for cancelled/payment_failed/expired
  subscriptions; admin-granted VIP (no subscription record) is never
  touched.
- Deploy: migration `payments.0002_vip_subscriptions` creates
  `vip_plans`/`vip_subscriptions`; `sql/06-vip-subscriptions.sql`
  (and `database/` copy) is the SQL-managed equivalent — run it only
  after the migration or instead of it on hand-managed installs.
