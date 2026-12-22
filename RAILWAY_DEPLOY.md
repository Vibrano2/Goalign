# Goalign backend on Railway (frontend stays on cPanel)

Why: cPanel host PostgreSQL is 10.23 (Django 6 needs 15+) and outbound
5432 is firewalled, so neither local PG nor Neon works there.

## Railway project setup (user, dashboard)
1. New project -> Deploy from GitHub repo `Vibrano2/Goalign`
   (needs these changes committed/pushed first, or use Railway CLI
   `railway up` from a local checkout -- install CLI via npm
   `@railway/cli`, NOT a curl|sh script).
2. Add database: New -> Database -> PostgreSQL (single node, NOT HA).
3. Backend service settings:
   - Root Directory: `django_backend`
   - Config-as-code path: `/django_backend/railway.toml`
   - Generate domain (gives `*.up.railway.app`) for first verification.
4. Variables on the backend service:
   - `DATABASE_URL=${{Postgres.DATABASE_URL}}` (reference variable;
     internal private-network URL, no sslmode needed)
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
5. BEFORE first backend deploy: restore Neon data (next section).
   Then deploy. preDeployCommand runs `migrate` then
   `apply_unmanaged_schema` (idempotent unmanaged tables).
   Healthcheck: `/api/health/` must return 200.
6. Create admin: Railway shell/CLI `railway run python manage.py
   createsuperuser`, then grant ADMIN/SUPERADMIN group or is_admin,
   enable 2FA, configure deposit addresses.

## Neon data migration (dump -> Railway Postgres, then drop Neon)

Decision: migrate Neon data only. Backend on Railway, database =
Railway Postgres; Neon kept read-only as rollback until verified,
then dropped. Order matters: restore into the EMPTY Railway DB
BEFORE the first backend deploy, so preDeploy `migrate` +
`apply_unmanaged_schema` run on top of restored data (both
idempotent for existing tables).

Credentials: connection strings only via environment variables /
secure entry. Never paste them in chat, commit them, or put them
in this repo. The dump file contains user/balance data: keep it
outside the repo, chmod 600, delete after verified cutover.

Prereq: PostgreSQL client tools >= Neon/Railway server version
(pg_dump, pg_restore, psql). Not present in the Muse sandbox
(checked 2026-12-22) -- run from a machine that has them, or
install postgresql-client there first.

1. Freeze writes: stop/pause anything writing to Neon (old backend
   is already DB-down on cPanel; confirm no other writer). Announce
   maintenance window; no registrations/deposits during cutover.
2. Get connection strings:
   - Neon: DIRECT (non-pooler) string from Neon console ->
     Connection Details, host WITHOUT `-pooler`, append
     `?sslmode=require`. Export as `NEON_URL` in your shell only.
   - Railway: Postgres service -> Variables -> `DATABASE_PUBLIC_URL`
     (public proxy URL; the internal `DATABASE_URL` only works
     inside Railway). Export as `RAILWAY_PG_URL` in your shell only.
3. Baseline counts on Neon (save output):
   `psql "$NEON_URL" -c "SELECT (SELECT count(*) FROM users) users,
   (SELECT count(*) FROM balances) balances,
   (SELECT coalesce(sum(amount),0) FROM balances) balance_sum;"`
   (adjust column name if balances schema differs -- check `\d balances`).
4. Dump (custom format, no owner/privileges so Railway role owns it):
   `pg_dump "$NEON_URL" --format=custom --no-owner --no-privileges
   --file=~/goalign-neon-$(date +%F).dump && chmod 600 ~/goalign-neon-*.dump`
5. Restore into empty Railway Postgres (must be empty: no backend
   deploy yet, no migrate run):
   `pg_restore --dbname="$RAILWAY_PG_URL" --no-owner --no-privileges
   --exit-on-error ~/goalign-neon-*.dump`
   Harmless warnings: missing extensions/roles already handled by
   --no-owner; any ERROR on tables/data = stop and investigate.
6. Verify counts on Railway match step 3 exactly (users, balances,
   balance_sum), plus spot-check a known user row.
7. Reset sequences (dump usually carries them, verify anyway):
   `psql "$RAILWAY_PG_URL" -c "SELECT setval(pg_get_serial_sequence('users','id'),
   coalesce((SELECT max(id) FROM users),1));"` -- repeat per
   serial/identity table, or run a DO block over pg_sequences.
8. If Neon schema predates current code (e.g. users.legacy_uid
   missing), apply numbered SQL in order AFTER restore, BEFORE
   first deploy: 03, 07, 08, 09 from `django_backend/sql/`
   (skip 04/05/06 -- superseded; do NOT run cpanel_full_schema.sql
   manually on a restored old-schema DB, it stops at legacy_uid).
   `psql "$RAILWAY_PG_URL" -v ON_ERROR_STOP=1 -f sql/03-...sql` etc.
9. First backend deploy: preDeploy `migrate` +
   `apply_unmanaged_schema` top up Django/unmanaged tables.
   Healthcheck 200, then login smoke with an EXISTING migrated
   user, check balance matches Neon, register a throwaway user,
   confirm OTP mail arrives.
10. Cutover DNS (next section). Keep Neon untouched as rollback
    for at least a few days of clean operation; only then delete
    the Neon project and the local dump file. Rollback before DNS
    switch = point DATABASE_URL back at Neon (sslmode fix in
    production.py supports it); after users write to Railway PG,
    rollback needs a reverse dump -- do not flip back casually.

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
$0.15/GB volume-mo, $0.05/GB egress. Small Django + single Postgres
typically lands ~$9-18/mo total. Set a usage alert/limit in Railway
billing. Free plan ($1 credit) is not enough for always-on + DB.
