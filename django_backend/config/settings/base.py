import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Load environment variables
load_dotenv(BASE_DIR / '.env')

SECRET_KEY = os.getenv('SECRET_KEY', 'unsafe-fallback-key-for-dev')

# Mock/paper finance (starter balances, mock deposits, fake addresses,
# seed data, self-service VIP). Off unless explicitly enabled;
# production settings refuse to start with it on.
ENABLE_MOCK_FINANCE = os.getenv('ENABLE_MOCK_FINANCE', 'false').lower() == 'true'

# Define apps
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.postgres',
    'rest_framework',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    
    # Local Apps
    'apps.authentication',
    'apps.ledger',
    'apps.wallets',
    'apps.audit',
    'apps.trading',
    'apps.payments',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True
STATIC_URL = '/static/'
STATICFILES_DIRS = [
    BASE_DIR / 'static',
]
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


TEST_RUNNER = 'config.test_runner.PostgresFinancialTestRunner'

REST_FRAMEWORK = {
    # API auth is JWT only. Django admin keeps using session auth via
    # middleware, independent of DRF authentication classes.
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_THROTTLE_RATES': {
        # Per-IP limit for credential endpoints (register/login/refresh).
        'auth': '10/min',
    },
}

# JWTs are signed with SECRET_KEY; no external auth provider or keys.
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=30),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,
}


# Ivorypay Business (IVB / Merchant API) — real deposits & payouts.
# The secret key is server-side only; never expose it to the frontend.
# IVORYPAY_ENABLED without a key fails closed (endpoints return 503);
# there is no fallback to mock crediting.
IVORYPAY_ENABLED = os.getenv('IVORYPAY_ENABLED', 'false').lower() == 'true'
IVORYPAY_SECRET_KEY = os.getenv('IVORYPAY_SECRET_KEY', '')
IVORYPAY_ENVIRONMENT = os.getenv('IVORYPAY_ENVIRONMENT', 'TEST').upper()
IVORYPAY_BASE_URL = os.getenv(
    'IVORYPAY_BASE_URL', 'https://api.ivorypay.io/api/v1'
).rstrip('/')
IVORYPAY_TIMEOUT_SECONDS = float(os.getenv('IVORYPAY_TIMEOUT_SECONDS', '20'))
# Pricing currency sent as baseFiat on crypto collections.
IVORYPAY_BASE_FIAT = os.getenv('IVORYPAY_BASE_FIAT', 'NGN').upper()
# Allowlists (docs: collections USDT/USDC on BSC_MAINNET/POLYGON, plus
# BSC_TESTNET in TEST; payouts also MAINNET/SOLANA/BITCOIN rails).
# Account-level route activation still applies on Ivorypay's side.
IVORYPAY_CRYPTO_DEPOSIT_NETWORKS = {
    'USDT': ['BSC_MAINNET', 'POLYGON', 'BSC_TESTNET'],
    'USDC': ['BSC_MAINNET', 'POLYGON', 'BSC_TESTNET'],
}
IVORYPAY_CRYPTO_PAYOUT_NETWORKS = {
    'USDT': ['BSC_MAINNET', 'POLYGON', 'MAINNET', 'SOLANA', 'BSC_TESTNET'],
    'USDC': ['BSC_MAINNET', 'POLYGON', 'MAINNET', 'SOLANA', 'BSC_TESTNET'],
    'BTC': ['BITCOIN'],
    'ETH': ['MAINNET'],
    'SOL': ['SOLANA'],
}
IVORYPAY_FIAT_CURRENCIES = [
    'NGN', 'ZAR', 'USD', 'XOF', 'XAF', 'KES', 'CDF', 'RWF', 'SLE',
    'UGX', 'ZMW', 'GHS',
]
IVORYPAY_MOBILE_MONEY_CURRENCIES = [
    'XOF', 'XAF', 'KES', 'CDF', 'RWF', 'SLE', 'UGX', 'ZMW',
]
# Fiat payout (bank transfer) currencies per IVB fiat-transfer docs.
# Bank list / account resolution validate against this, not the
# broader collection list above.
IVORYPAY_BANK_PAYOUT_CURRENCIES = [
    'NGN', 'KES', 'GHS', 'ZAR', 'XOF', 'USD',
]
# Fiat/mobile-money deposits settle into this token balance.
IVORYPAY_SETTLEMENT_TOKEN = os.getenv('IVORYPAY_SETTLEMENT_TOKEN', 'USDT').upper()

# VIP subscriptions (Ivorypay recurring crypto billing). Prices are
# MONTHLY subscription prices in IVORYPAY_VIP_CURRENCY, defaulting to
# the VIP package prices shown in the client. Adjust BEFORE first use:
# the Ivorypay planCode is created lazily per level and stored; if the
# configured amount/currency/interval later differs from the stored
# plan, a NEW Ivorypay plan is created for new subscribers (existing
# subscribers keep their original plan/price until they re-subscribe).
# The plan currency must be enabled for the business in Ivorypay
# (COLLECTION_CURRENCY_NOT_ENABLED otherwise).
IVORYPAY_VIP_CURRENCY = os.getenv('IVORYPAY_VIP_CURRENCY', 'USD').upper()
IVORYPAY_VIP_PLANS = {
    1: {'amount': '50', 'interval': 'MONTHLY'},
    2: {'amount': '500', 'interval': 'MONTHLY'},
    3: {'amount': '3000', 'interval': 'MONTHLY'},
    4: {'amount': '5000', 'interval': 'MONTHLY'},
    5: {'amount': '10000', 'interval': 'MONTHLY'},
    6: {'amount': '50000', 'interval': 'MONTHLY'},
    7: {'amount': '100000', 'interval': 'MONTHLY'},
    8: {'amount': '300000', 'interval': 'MONTHLY'},
}

# Mobile-money phone country must match the currency's countries
# (docs: XOF = Senegal/Côte d'Ivoire/Benin/Burkina Faso, etc.).
IVORYPAY_MOBILE_MONEY_CALLING_CODES = {
    'XOF': ['221', '225', '229', '226'],
    'XAF': ['237', '241', '242'],
    'KES': ['254'], 'ZMW': ['260'], 'UGX': ['256'], 'RWF': ['250'],
    'CDF': ['243'], 'SLE': ['232'],
}

# Email / SMTP (used for email verification OTP & password reset codes)
EMAIL_HOST = os.getenv('EMAIL_HOST', '')
EMAIL_BACKEND = os.getenv(
    'EMAIL_BACKEND',
    'django.core.mail.backends.smtp.EmailBackend'
    if EMAIL_HOST
    else 'django.core.mail.backends.console.EmailBackend',
)
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'true').lower() == 'true'
EMAIL_USE_SSL = os.getenv('EMAIL_USE_SSL', 'false').lower() == 'true'
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'noreply@goaling.us')
