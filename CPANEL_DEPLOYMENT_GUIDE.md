# Goalign - Complete cPanel Deployment Guide
### Frontend (`http://goaling.us` / `https://goaling.us`) & Backend (`api.goaling.us`)

This guide walks you through deploying both the **React Frontend** and the **Django Backend** entirely on **cPanel**.

---

## 📦 Ready-to-Upload Deployment Packages

Two pre-packaged ZIP files have been generated in your project root:

| Package | Target on cPanel | Contents |
|---------|-----------------|----------|
| `goalign-frontend-cpanel-public_html.zip` (~433 KB) | `/home/username/public_html` | Production React SPA (`index.html`, `assets/`, `.htaccess` with SPA rewrites) |
| `goalign-django-cpanel-deploy.zip` (~1.47 MB) | `/home/username/api.goaling.us` *(or `django_backend`)* | Django backend code, `passenger_wsgi.py`, static files, and database migrations |

---

## Part 1: Deploy the Frontend to `http://goaling.us`

1. **Log in to cPanel** and open **File Manager**.
2. Navigate to your root web directory: **`public_html`**
   *(If you have old files or a default `index.php`/`index.html`, you can move them to a backup folder or delete them)*.
3. Click **Upload** at the top, and upload:
   📁 **`goalign-frontend-cpanel-public_html.zip`**
4. Once uploaded, right-click the file in File Manager and select **Extract**.
5. Ensure the extracted files are directly in `public_html`:
   - `index.html`
   - `.htaccess` *(make sure "Show Hidden Files" is enabled in File Manager Settings)*
   - `assets/` (CSS & JS bundles)
   - `logo.svg`, `favicon.svg`
6. Delete `goalign-frontend-cpanel-public_html.zip` from File Manager.

✅ **Test Frontend**: Visit **`http://goaling.us`** (or `https://goaling.us` if SSL is active). Your Goalign frontend will load immediately.

---

## Part 2: Set Up Backend Subdomain (`api.goaling.us`)

1. In cPanel, navigate to **Domains** (or **Subdomains**).
2. Create subdomain:
   - **Subdomain**: `api`
   - **Domain**: `goaling.us`
   - **Document Root**: `/home/username/api.goaling.us`
3. Click **Create**.
4. *(Optional / Recommended)*: Under **SSL/TLS Status**, run **AutoSSL** for `api.goaling.us` and `goaling.us`.

---

## Part 3: Deploy the Django Backend

1. In cPanel File Manager, open the subdomain directory: **`/home/username/api.goaling.us`**
2. Click **Upload**, and upload:
   📁 **`goalign-django-cpanel-deploy.zip`**
3. Right-click the zip file and click **Extract**.
4. Confirm `passenger_wsgi.py`, `manage.py`, and `config/` are directly inside `/home/username/api.goaling.us`.

---

## Part 4: Configure "Setup Python App" in cPanel

1. In cPanel, find and open **Setup Python App** (under the **Software** section).
2. Click **Create Application**:
   - **Python version**: Select `3.10`, `3.11`, or `3.12`.
   - **Application root**: `api.goaling.us`
   - **Application URL**: Select `api.goaling.us`
   - **Application startup file**: `passenger_wsgi.py`
   - **Application Entry point**: `application`
3. Click **Create** (top right corner).

---

## Part 5: Install Dependencies in Virtual Environment

1. At the top of your newly created Python App page, copy the activation command shown, e.g.:
   ```bash
   source /home/username/virtualenv/api.goaling.us/3.11/bin/activate && cd /home/username/api.goaling.us
   ```
2. Open the **Terminal** in cPanel (or connect via SSH), paste that command and press **Enter**.
3. Install the dependencies (includes Django & PostgreSQL driver `psycopg2-binary`):
   ```bash
   pip install -r requirements.txt
   ```

---

## Part 6: Set Environment Variables (PostgreSQL & Production)

In the **Setup Python App** page, scroll down to **Configuration files & Environment variables** and add:

| Name | Recommended Value | Notes |
|------|-------------------|-------|
| `DJANGO_SETTINGS_MODULE` | `config.settings.production` | Enables production settings |
| `SECRET_KEY` | *(A long random secret string)* | e.g. `django-insecure-goaling-prod-2026-key` |
| `DEBUG` | `false` | Security requirement |
| `ALLOWED_HOSTS` | `api.goaling.us,goaling.us,www.goaling.us` | Permits requests to these hosts |
| `CORS_ALLOWED_ORIGINS` | `https://goaling.us,http://goaling.us,https://www.goaling.us,http://www.goaling.us` | Permits frontend fetch calls |
| `CSRF_TRUSTED_ORIGINS` | `https://goaling.us,http://goaling.us,https://www.goaling.us,http://www.goaling.us,https://api.goaling.us,http://api.goaling.us` | Prevents CSRF 403 errors |
| `DB_ENGINE` | `django.db.backends.postgresql` | PostgreSQL backend |
| `PGDATABASE` | `goaling_db` *(or cPanel Postgres DB name)* | PostgreSQL Database name |
| `PGUSER` | `postgres` *(or cPanel Postgres user)* | PostgreSQL Username |
| `PGPASSWORD` | *(Your PostgreSQL password)* | PostgreSQL Password |
| `PGHOST` | `127.0.0.1` | PostgreSQL Host |
| `PGPORT` | `5432` | PostgreSQL Port |
| `ENABLE_MOCK_FINANCE` | `false` | Production fintech mode |

Click **Save**.

---

## Part 7: Run Migrations & Superuser

In the cPanel **Terminal** (inside the active virtual environment):
```bash
python manage.py migrate
python manage.py createsuperuser
```

---

## Part 8: Restart and Verify

1. In **Setup Python App**, click the **Restart** button.
2. Verify Backend:
   - Visit: **`http://api.goaling.us/admin`** (or `https://api.goaling.us/admin`).
3. Verify Frontend:
   - Visit: **`http://goaling.us`** (or `https://goaling.us`).
