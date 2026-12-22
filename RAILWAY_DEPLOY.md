# Goalign backend on Railway, database on Neon (frontend stays on cPanel)

Why: cPanel host PostgreSQL is 10.23 (Django 6 needs 15+) and outbound
5432 is firewalled, so the backend cannot run there. Decision: backend
on Railway, database = Neon only. No Railway Postgres, no data
migration -- existing Neon users/balances stay where they are.

## Railway project setup (user, dashboard)
1. New project -> Deploy from GitHub repo `Vibrano2/Goalign`
   (needs these changes committed/pushed first, or use Railway CLI
   `railway up` from a local checkout -- install CLI via npm
   `@railway/cli`, NOT a curl|sh script).
2. Do NOT add a Railway database. Neon is the only database.
3. Backend service settings:
   - Root Directory: `django_backend`
   - Config-as-code path: `/django_backend/railway.toml`
   - Generate domain (gives `*.up.railway.app`) for first verification.
4. Variables on the backend service:
   - `DATABASE_URL` = Neon POOLED connection string (host WITH
     `-pooler`) with `?sslmode=require` appended, pasted only into
     Railway service variables. Never paste it in chat, commit it,
     or put it in this repo. production.py honors sslmode from the
     URL query string.
   - `DJANGO_SETTINGS_MODULE=config.settings.production`
   - `SECRET_KEY` = fresh generated value (Railway variable generator
     or `python -c "import secrets;print(secrets.token_urlsafe(50))"`)
   - `ALLOWED_HOSTS=api.goaling.us` (the `*.up.railway.app` host is
     auto-added from RAILWAY_PUBLIC_DOMAIN in production.py)
   - `CORS_ALLOWED_ORIGINS=https://goaling.us,https://www.goaling.us,https://admin.goaling.us`
   - `CSRF_TRUSTED_ORIGINS=https://api.goaling.us,https://admin.goaling.us`
   - `ENABLE_MOCK_FINANCE=false`
   - SMTP (from cPanel mailbox noreply@goaling.us):
     `EMAIL_HOST=mail.goaling.us`, `EMAIL_PORT=587`,
     `EMAIL_HOST_USER=noreply@goaling.us`, `EMAIL_HOST_PASSWORD=<mailbox password>`,
     `EMAIL_USE_TLS=true`, `EMAIL_USE_SSL=false`,
     `DEFAULT_FROM_EMAIL=noreply@goaling.us`
     NOTE: Railway may block outbound SMTP ports on some plans;
     if OTP mail fails, switch to an HTTPS email API (Resend/SES).
5. Before first deploy, protect Neon (next section). Then deploy.
   preDeployCommand runs `migrate` then `apply_unmanaged_schema`
   (idempotent unmanaged tables) against Neon.
   Healthcheck: `/api/health/` must return 200.
6. Create/verify admin: Railway shell/CLI `railway run python
   manage.py createsuperuser` (skip if an admin user already exists
   in Neon), then grant ADMIN/SUPERADMIN group or is_admin,
   enable 2FA, configure deposit addresses.

## Neon safety + schema top-up (no migration)

Existing data stays in Neon; the only writes are Django migrations
and the idempotent unmanaged-schema bundle. Treat first deploy as a
production schema change:

1. In the Neon console, create a branch (or restore point / backup)
   of the production branch BEFORE first deploy, so a bad migration
   can be rolled back. Note the branch name/time.
2. Baseline counts (Neon SQL editor or psql with the direct
   non-pooler string, shell env only -- never chat/repo):
   `SELECT (SELECT count(*) FROM users) users,
   (SELECT count(*) FROM balances) balances,
   (SELECT coalesce(sum(amount),0) FROM balances) balance_sum;`
   (adjust column name if balances schema differs -- check `\d balances`).
3. If Neon schema predates current code (e.g. users.legacy_uid
   missing), apply numbered SQL in order BEFORE first deploy:
   03, 07, 08, 09 from `django_backend/sql/` (skip 04/05/06 --
   superseded; do NOT run cpanel_full_schema.sql on the existing
   DB, it stops at legacy_uid). Run via Neon SQL editor or
   `psql "$NEON_DIRECT_URL" -v ON_ERROR_STOP=1 -f sql/03-...sql` etc.
   Freeze writes during this window (old cPanel backend is already
   DB-down; confirm no other writer).
4. Deploy backend. preDeploy `migrate` + `apply_unmanaged_schema`
   top up Django/unmanaged tables on Neon.
5. Verify: healthcheck 200, counts match step 2 exactly, login
   smoke with an EXISTING Neon user, balance matches, register a
   throwaway user, confirm OTP mail arrives. If anything is off,
   stop and restore from the Neon branch/backup in step 1 before
   letting users write.
6. Keep the Neon branch/backup until a few days of clean operation,
   then delete it. Rotate the Neon password if the connection
   string was ever pasted anywhere exposed, and update the Railway
   `DATABASE_URL` variable to match.

## Custom domain api.goaling.us
1. Railway backend service -> Settings -> Networking -> Custom Domain
   -> `api.goaling.us`; Railway shows a CNAME target
   (`<id>.up.railway.app`) and a TXT verification record.
2. In Namecheap DNS (cPanel Zone Editor or Namecheap MCP DNS tools):
   - DELETE the existing `api` A record pointing at the cPanel host.
   - ADD CNAME `api` -> Railway target (TTL 300 during cutover).
   - ADD the TXT verification record exactly as Railway shows.
   - Do NOT touch goaling.us / admin.goaling.us records (frontend
     stays on cPanel) or MX/SPF/DKIM (mail stays on cPanel).
3. Wait for Railway TLS issuance, verify
   `https://api.goaling.us/api/health/` 200, then login smoke test.
4. Old cPanel Python app can then be stopped; keep backups.

## Cost (Hobby)
Hobby $5/mo incl. $5 usage; usage $20/vCPU-mo, $10/GB RAM-mo,
$0.15/GB volume-mo, $0.05/GB egress. Small Django service (no
Railway database; Neon billed separately on its own plan)
typically lands ~$5-12/mo on Railway. Set a usage alert/limit in
Railway billing. Free plan ($1 credit) is not enough for always-on.
