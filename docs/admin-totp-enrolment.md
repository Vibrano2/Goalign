# Admin TOTP enrolment (mandatory for money actions)

From the P0 closure build, every admin money action requires an
enrolled authenticator app plus a fresh 6-digit code. There is no
bypass and no password-only path:

- React admin (admin.goaling.us): deposit approve/reject,
  deposit-address changes, withdrawal approve/reject, manual
  funding, VIP changes, KYC changes.
- Superadmin (superadmin.goaling.us): deposit queue,
  withdrawals queue, KYC queue, P2P dispute resolution, and
  VIP/KYC/admin-flag edits on the account change form.

An unenrolled admin gets `totp_enrollment_required` (API) or the
same message in the superadmin, and nothing moves.

## Enrol (owner, one time)

The superadmin login `gadwaytech` resolves to the same Goaling
admin account (`admin@goaling.us`) for step-up checks, so one
enrolment covers both hosts:

1. Sign in at admin.goaling.us as `admin@goaling.us`.
2. Open Mine, then Security.
3. Enable two-factor authentication: scan the QR code with an
   authenticator app (Google Authenticator, Authy, 1Password),
   enter the 6-digit code to confirm.
4. Keep the authenticator backup/recovery in a safe place. If the
   phone is lost, money actions stay blocked until enrolment is
   reset server-side by the operator.

If a distinct superadmin mailbox/account is created later, enrol
that account separately the same way.

## Second approver for no-txid deposits

No-transaction-ID deposit approval is maker-checker: the first
admin records amount + reason (nothing credits), a second,
distinct admin approving the same amount credits. The first
approver cannot be the second, and the depositor can be neither.

Today there is effectively one admin identity, so no-txid
approvals will block at "awaiting second approval" until a second
admin account exists and is enrolled. Owner decision needed:
who is the second approver (separate account, own authenticator,
granted admin from superadmin). Until then, deposits with a real
transaction ID still credit through on-chain verification, which
is unchanged.

Per-asset caps bound no-txid approvals (BTC 1, ETH 50,
USDT/USDC/PYUSD 100000, SOL 5000, others in code); override with
`DEPOSIT_NO_TXID_CAP_<ASSET>`. `DEPOSIT_NO_TXID_MODE=disabled`
removes the no-txid path entirely. Single-admin approval cannot
be re-enabled by any flag.
