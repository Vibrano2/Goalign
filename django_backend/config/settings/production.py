from .base import *
import sys

DEBUG = False

from urllib.parse import parse_qs, unquote, urlparse

# Fail closed: production must configure its own secret, hosts, and CORS
# origins explicitly. No wildcard or known-value fallbacks.
_KNOWN_EXAMPLE_SECRETS = {
    'unsafe-fallback-key-for-dev',
    'django-insecure-goaling-prod-2026-key',
    'change-me', 'changeme', 'secret', 'your-secret-key',
}
if (not os.getenv('SECRET_KEY')
        or SECRET_KEY in _KNOWN_EXAMPLE_SECRETS
        or SECRET_KEY.startswith('django-insecure-')
        or len(SECRET_KEY) < 32):
    print('FATAL: SECRET_KEY must be a generated secret of at least 32 '
          'characters in production (example/dev values are rejected). '
          'Generate one with: python -c "from django.core.management.utils '
          'import get_random_secret_key; print(get_random_secret_key())"')
    sys.exit(1)

# Email OTP / password reset are always enabled, so production must be
# able to actually deliver mail. Fail closed instead of silently
# claiming "code sent" (audit H11).
if not EMAIL_HOST or not DEFAULT_FROM_EMAIL:
    print('FATAL: EMAIL_HOST and DEFAULT_FROM_EMAIL must be set in '
          'production (email OTP and password reset depend on SMTP). '
          'See CPANEL_DEPLOYMENT_GUIDE.md / django_backend/.env.example.')
    sys.exit(1)

ALLOWED_HOSTS = [h.strip() for h in os.getenv('ALLOWED_HOSTS', '').split(',') if h.strip()]
# Railway/Render inject the public hostname; allow it without hardcoding.
for _var in ('RAILWAY_PUBLIC_DOMAIN', 'RENDER_EXTERNAL_HOSTNAME'):
    _host = os.getenv(_var, '').strip()
    if _host and _host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_host)
if not ALLOWED_HOSTS or '*' in ALLOWED_HOSTS:
    print('FATAL: ALLOWED_HOSTS must list explicit hosts in production.')
    sys.exit(1)

CORS_ALLOWED_ORIGINS = [o.strip() for o in os.getenv('CORS_ALLOWED_ORIGINS', '').split(',') if o.strip()]
if not CORS_ALLOWED_ORIGINS:
    print('FATAL: CORS_ALLOWED_ORIGINS must list explicit origins in production.')
    sys.exit(1)
CORS_ALLOW_ALL_ORIGINS = False

database_url = os.getenv('DATABASE_URL')
if database_url:
    url = urlparse(database_url)
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': url.path[1:],
            'USER': unquote(url.username or ''),
            'PASSWORD': unquote(url.password or ''),
            'HOST': url.hostname,
            'PORT': url.port or 5432,
        }
    }
    # Honor ?sslmode=require (Neon / Railway public URL); internal
    # Railway DATABASE_URL has no sslmode and stays plain.
    _sslmode = parse_qs(url.query).get('sslmode', [None])[0]
    if _sslmode:
        DATABASES['default']['OPTIONS'] = {'sslmode': _sslmode}
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('DB_NAME') or os.getenv('PGDATABASE'),
            'USER': os.getenv('DB_USER') or os.getenv('PGUSER'),
            'PASSWORD': os.getenv('DB_PASSWORD') or os.getenv('PGPASSWORD', ''),
            'HOST': os.getenv('DB_HOST') or os.getenv('PGHOST', 'localhost'),
            'PORT': os.getenv('DB_PORT') or os.getenv('PGPORT', '5432'),
        }
    }

if not DATABASES['default']['NAME']:
    print("FATAL: Database configuration is missing.")
    sys.exit(1)

ENABLE_MOCK_FINANCE = os.getenv('ENABLE_MOCK_FINANCE', 'false').lower() == 'true'
if ENABLE_MOCK_FINANCE:
    print("FATAL: ENABLE_MOCK_FINANCE must not be true in production.")
    sys.exit(1)

# Security Settings
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_CONTENT_TYPE_NOSNIFF = True
