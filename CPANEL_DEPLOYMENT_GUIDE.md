# Goalign — cPanel Deployment Guide

Frontend `https://goaling.us`, backend `https://api.goaling.us`,
admin UI `https://admin.goaling.us` (same frontend bundle; the app
shows the admin UI on the admin hostname, and the API enforces admin
permission server-side — the subdomain alone is not a security
boundary).

There are no prebuilt ZIPs in the repo: build the frontend and upload
the backend source as below.

## 1. Build the frontend (on your machine)

```bash
cd client
cp .env.example .env   # then edit .env
npm ci
npm run build          # output: client/dist/
```

Set in `client/.env` **before** building (Vite inlines `VITE_*` at
build time; changing them later requires a rebuild):

| Name | Value |
|---|---|
| `VITE_API_BASE_URL` | `https://api.goaling.us` (required unless the API is same-origin; without it the bundle uses same-origin relative requests — it never falls back to another deployment) |
| `VITE_ADMIN_HOST` | `admin.goaling.us` |

Never put secrets in `VITE_*` variables — they ship in the bundle.

Upload the **contents** of `client/dist/` (including `.htaccess`) to
`public_html` for `goaling.us`, and the same contents to the document
root of the `admin.goaling.us` subdomain.

## 2. Backend subdomain + Python app

1. cPanel → Domains: create `api.goaling.us` (document root e.g.
   `/home/username/api.goaling.us`) and `admin.goaling.us` (frontend).
   Run AutoSSL for `goaling.us`, `www`, `api`, and `admin`.
2. Upload the `django_backend/` contents into the `api` document root
   (`passenger_wsgi.py`, `manage.py`, `config/`, `apps/`, `sql/`, …).
   Prefer keeping the code outside `public_html`; if it must sit in a
   web-served directory, add deny rules for `*.py`, `.env`, and `sql/`.
3. cPanel → Setup Python App → Create:
   - **Python version: 3.12 or newer** (Django 6 requires ≥ 3.12).
   - Application root: `api.goaling.us`
   - Application URL: `api.goaling.us`
   - Startup file: `passenger_wsgi.py`, entry point: `application`
4. In the app virtualenv (activation command shown by cPanel):

```bash
pip install -r requirements.txt
```

## 3. Database

Create a PostgreSQL database and a **least-privilege** user that owns
only that database (not the `postgres` superuser, no superuser /
createdb / createrole rights). Note the DB name, user, password, host
(usually `127.0.0.1`) and port (`5432`).

## 4. Environment variables

Set these in Setup Python App → Environment variables (see also
`django_backend/.env.example`). Only variables the code actually
reads are listed.

| Name | Value / notes |
|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.production` |
| `SECRET_KEY` | Generated, unique, ≥ 32 chars. Generate with `python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"`. Production rejects example/dev/short values. It signs JWTs — treat it as a master key. |
| `ALLOWED_HOSTS` | `api.goaling.us,admin.goaling.us` (explicit hosts; `*` is rejected) |
| `CORS_ALLOWED_ORIGINS` | `https://goaling.us,https://www.goaling.us,https://admin.goaling.us` |
| `CSRF_TRUSTED_ORIGINS` | `https://api.goaling.us,https://admin.goaling.us` |
| `DB_NAME` / `DB_USER` / `DB_PASSWORD` | Least-privilege DB credentials from step 3 |
| `DB_HOST` / `DB_PORT` | `127.0.0.1` / `5432` |
| `ENABLE_MOCK_FINANCE` | `false` (production refuses to start if `true`) |
| `EMAIL_HOST` | SMTP host (required — see step 6) |
| `EMAIL_PORT` | Usually `587` (TLS) or `465` (SSL) |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` | SMTP credentials |
| `EMAIL_USE_TLS` | `true` for port 587 |
| `EMAIL_USE_SSL` | `true` only for port 465 (and `EMAIL_USE_TLS=false`) |
| `DEFAULT_FROM_EMAIL` | Verified sender, e.g. `noreply@goaling.us` (required) |

## 5. Migrate, apply SQL, collect static, create admin

Core tables (`users`, `balances`, `orders`, `ledger_*`,
`withdrawal_requests`, …) are **unmanaged**: Django migrations do not
create them. The order matters:

```bash
# 1. Django-managed tables first (auth, profiles, account_security,
#    audit_logs, manual_deposits, deposit_address_configs, …)
python manage.py migrate

# 2. Unmanaged tables: apply the bundled schema
psql -h 127.0.0.1 -U <db_user> -d <db_name> -f sql/cpanel_full_schema.sql
```

`sql/cpanel_full_schema.sql` is the concatenation of `schema.sql` +
`01` + `02` + `03` + `07` + `08` + `09` (all idempotent). Do **not**
apply `04` (Django-managed), `05` or `06` (deprecated; the payment
provider and VIP subscriptions were removed — see
`sql/09-ivorypay-removal.sql`, which also documents the optional
manual drop of the orphaned legacy tables after backup).

Upgrading an existing database instead: run `migrate`, then apply
`sql/03-*.sql`, `sql/07-*.sql`, `sql/08-*.sql`, `sql/09-*.sql` in that
order (01/02 are also safe to re-run). The `database/` directory
mirrors `sql/` (plus `00-initial-schema.sql` = `schema.sql`).

Then:

```bash
python manage.py collectstatic --noinput
python manage.py createsuperuser
```

Grant Goalign admin explicitly (staff/superuser alone does not grant
financial back-office access): put the user in the `ADMIN` (or
`SUPERADMIN`) Django group, or set `is_admin` on their Goalign
account. This also gates the sensitive Django-admin queue/report
pages.

## 6. Email (required)

Email OTP verification and password reset are always enabled, so
production **refuses to start** without `EMAIL_HOST` and
`DEFAULT_FROM_EMAIL`. Configure real SMTP (step 4), make sure the
sender domain has SPF/DKIM set up, then test before launch:

```bash
python manage.py shell -c "from django.core.mail import send_mail; print(send_mail('Goalign SMTP test', 'test', None, ['you@example.com']))"
```

It must print `1` and the mail must arrive. Also test register →
verification code and forgot-password end to end. Send failures are
logged server-side (the API response stays generic to avoid leaking
account existence).

## 7. Restart and verify

1. Setup Python App → Restart.
2. `https://api.goaling.us/api/health` returns OK.
3. `https://goaling.us` loads and login/register work (check the
   browser network tab: API calls go to `api.goaling.us`).
4. `https://admin.goaling.us` shows the admin UI after admin login.
5. `https://api.goaling.us/admin/` loads with static assets (CSS).

## Notes

- Deposits are manual: configure deposit addresses in the admin
  (manual deposits panel), users send crypto and submit the txid for
  admin verification. Withdrawals are crypto-only, admin-approved
  with the external payout txid recorded.
- VIP levels are 0–5, granted by an admin; there is no VIP purchase.
- Chart history (Trade/Futures) is proxied by the backend at
  `GET /api/market/kline` (authenticated, allowlisted Bybit public
  kline params, cached 10s). No web-server rewrite is needed, but
  the Python app must be able to make outbound HTTPS requests to
  `api.bybit.com`; if the host blocks outbound traffic the pages
  show "Chart history unavailable" instead of crashing. Live
  ticker/order-book updates use a direct browser WebSocket to
  `stream.bybit.com`.
