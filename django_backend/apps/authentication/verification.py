"""Email OTP verification and RFC 6238 TOTP 2FA helpers (stdlib only)."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import timedelta
from urllib.parse import quote

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .models import AccountSecurity


def get_or_create_security(account):
    sec, _ = AccountSecurity.objects.get_or_create(account=account)
    return sec


def generate_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode('ascii').rstrip('=')


def _totp_at(secret, counter):
    padded = secret.upper() + '=' * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    msg = struct.pack('>Q', counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1000000
    return f'{code:06d}'


def verify_totp_code(secret, code, window=1):
    if not secret or not code:
        return False
    code = str(code).strip()
    if len(code) != 6 or not code.isdigit():
        return False
    now_counter = int(time.time() // 30)
    for delta in range(-window, window + 1):
        if hmac.compare_digest(_totp_at(secret, now_counter + delta), code):
            return True
    return False


def build_otpauth_uri(email, secret, issuer='Goalign'):
    label = quote(f'{issuer}:{email}')
    issuer_q = quote(issuer)
    return f'otpauth://totp/{label}?secret={secret}&issuer={issuer_q}&digits=6&period=30'


def send_email_otp(account):
    sec = get_or_create_security(account)
    code = f'{secrets.randbelow(1000000):06d}'
    sec.email_otp_code = code
    sec.email_otp_expires_at = timezone.now() + timedelta(minutes=10)
    sec.save(update_fields=['email_otp_code', 'email_otp_expires_at', 'updated_at'])

    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@goaling.us')
    try:
        send_mail(
            subject='Goalign Email Verification Code',
            message=f'Your Goalign verification code is: {code}\n\nThis code expires in 10 minutes.',
            from_email=from_email,
            recipient_list=[account.email],
            fail_silently=True,
        )
    except Exception:
        pass
    return code


def serialize_security(sec, account):
    return {
        'email': account.email,
        'is_admin': bool(account.is_admin),
        'email_verified': bool(sec.email_verified),
        'email_verified_at': sec.email_verified_at.isoformat() if sec.email_verified_at else None,
        'totp_enabled': bool(sec.totp_enabled),
        'totp_enabled_at': sec.totp_enabled_at.isoformat() if sec.totp_enabled_at else None,
    }
