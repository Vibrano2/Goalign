"""Email OTP verification and RFC 6238 TOTP 2FA helpers (stdlib only).

Security properties (audit v2 C1/H1/H2/H3/M5):
- OTPs are purpose-separated (email_verify vs password_reset) and stored
  only as HMAC-SHA256 hashes keyed by SECRET_KEY; a database read does
  not reveal live codes, and a verify code is not a reset code.
- Each code allows at most OTP_MAX_ATTEMPTS wrong guesses, then it is
  invalidated; consumption happens under a row lock so a code is
  single-use even under concurrent requests.
- Re-issuing a code is rate-limited per account (resend cooldown), so
  forgot-password cannot be used to spam an inbox or repeatedly
  overwrite a victim's pending code.
- TOTP failures are counted per account with a temporary lockout, so
  distributed guessing against login/reset/withdrawal step-up is bounded
  even when per-IP throttling is evaded.
"""
import base64
import hashlib
import hmac
import logging
import os
import secrets
import struct
import time
from datetime import timedelta
from urllib.parse import quote

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from .models import AccountSecurity

logger = logging.getLogger(__name__)

PURPOSE_EMAIL_VERIFY = 'email_verify'
PURPOSE_PASSWORD_RESET = 'password_reset'

OTP_TTL = timedelta(minutes=10)
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN = timedelta(seconds=60)
TOTP_MAX_FAILURES = 5
TOTP_LOCKOUT = timedelta(minutes=15)

_OTP_FIELDS = {
    PURPOSE_EMAIL_VERIFY: (
        'email_verify_otp_hash', 'email_verify_otp_expires_at',
        'email_verify_otp_attempts', 'email_verify_otp_last_sent_at',
    ),
    PURPOSE_PASSWORD_RESET: (
        'password_reset_otp_hash', 'password_reset_otp_expires_at',
        'password_reset_otp_attempts', 'password_reset_otp_last_sent_at',
    ),
}

_OTP_EMAIL = {
    PURPOSE_EMAIL_VERIFY: (
        'Goalign Email Verification Code',
        'Your Goalign email verification code is: {code}\n\n'
        'This code expires in 10 minutes. If you did not request it, '
        'you can ignore this email.',
        'Verify your email address',
        'Use this code to verify your email address and finish '
        'setting up your Goalign account.',
        'If you did not request it, you can ignore this email.',
    ),
    PURPOSE_PASSWORD_RESET: (
        'Goalign Password Reset Code',
        'Your Goalign password reset code is: {code}\n\n'
        'This code expires in 10 minutes. If you did not request a '
        'password reset, you can ignore this email; your password '
        'will not change.',
        'Reset your password',
        'Use this code to reset your Goalign password.',
        'If you did not request a password reset, you can ignore '
        'this email; your password will not change.',
    ),
}


def _logo_url():
    return (getattr(settings, 'EMAIL_LOGO_URL', '')
            or os.environ.get('EMAIL_LOGO_URL')
            or 'https://goaling.us/logo.png?v=20261227')


def _otp_html(heading, purpose_line, code, ignore_line):
    logo = _logo_url()
    return f'''<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml">
<head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{heading} - Goalign</title></head>
<body style="margin:0;padding:0;background-color:#eef2f7;font-family:Arial,Helvetica,sans-serif;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#eef2f7;padding:24px 12px;">
<tr><td align="center">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="width:100%;max-width:560px;background-color:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #dbe4ef;">
<tr><td align="center" style="background-color:#03045E;padding:28px 24px 24px 24px;border-bottom:4px solid #00B4D8;">
<img src="{logo}" alt="Goalign" width="200" style="display:block;width:200px;max-width:70%;height:auto;border:0;">
</td></tr>
<tr><td style="padding:32px 32px 8px 32px;color:#0f1e3d;">
<h1 style="margin:0 0 12px 0;font-size:24px;line-height:1.25;color:#03045E;">{heading}</h1>
<p style="margin:0 0 8px 0;font-size:15px;line-height:1.6;color:#334155;">Hello,</p>
<p style="margin:0;font-size:15px;line-height:1.6;color:#334155;">{purpose_line}</p>
</td></tr>
<tr><td align="center" style="padding:24px 32px 8px 32px;">
<table role="presentation" cellpadding="0" cellspacing="0"><tr>
<td align="center" style="background-color:#eef6fb;border:1px solid #bfe3f2;border-radius:12px;padding:18px 28px;">
<span style="font-family:'Courier New',Courier,monospace;font-size:36px;font-weight:bold;letter-spacing:10px;color:#03045E;">{code}</span>
</td></tr></table>
<p style="margin:14px 0 0 0;font-size:13px;color:#64748b;">This code expires in <strong>10 minutes</strong>.</p>
</td></tr>
<tr><td style="padding:20px 32px 28px 32px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
<td style="background-color:#fff8e6;border-left:4px solid #00B4D8;border-radius:8px;padding:14px 16px;font-size:13px;line-height:1.6;color:#475569;">
<strong style="color:#03045E;">Keep it secret:</strong> never share this code with anyone. Goalign will never ask you for it. {ignore_line}
</td></tr></table>
</td></tr>
<tr><td align="center" style="background-color:#03045E;padding:18px 24px;">
<p style="margin:0;font-size:12px;line-height:1.6;color:#cbd5e1;">Goalign &middot; <a href="https://goaling.us" style="color:#00B4D8;text-decoration:none;">goaling.us</a></p>
</td></tr>
</table>
</td></tr></table>
</body></html>'''


def get_or_create_security(account):
    sec, _ = AccountSecurity.objects.get_or_create(account=account)
    return sec


def get_security(account):
    """Existing security row or None (never creates one)."""
    if account is None:
        return None
    return AccountSecurity.objects.filter(account=account).first()


def username_for_email(email):
    # Django usernames cap at 150 chars; emails can be longer.
    if len(email) <= 150:
        return email
    return 'u_' + hashlib.sha256(email.encode('utf-8')).hexdigest()[:24]


# ---------------------------------------------------------------- TOTP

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


def check_totp(sec, code, secret=None):
    """Verify a TOTP code against sec, counting failures per account.

    Returns True/False. After TOTP_MAX_FAILURES consecutive failures the
    account's TOTP checks lock for TOTP_LOCKOUT (even correct codes are
    refused) and the counter resets, bounding online guessing to
    5 tries per lockout window. Callers should pass a row-locked sec
    when inside a transaction.
    """
    now = timezone.now()
    if sec.totp_locked_until and now < sec.totp_locked_until:
        return False
    if verify_totp_code(secret if secret is not None else sec.totp_secret, code):
        if sec.totp_failed_attempts or sec.totp_locked_until:
            sec.totp_failed_attempts = 0
            sec.totp_locked_until = None
            sec.save(update_fields=[
                'totp_failed_attempts', 'totp_locked_until', 'updated_at'])
        return True
    sec.totp_failed_attempts = (sec.totp_failed_attempts or 0) + 1
    if sec.totp_failed_attempts >= TOTP_MAX_FAILURES:
        sec.totp_failed_attempts = 0
        sec.totp_locked_until = now + TOTP_LOCKOUT
    sec.save(update_fields=[
        'totp_failed_attempts', 'totp_locked_until', 'updated_at'])
    return False


def totp_locked(sec):
    return bool(sec and sec.totp_locked_until
                and timezone.now() < sec.totp_locked_until)


# ----------------------------------------------------------------- OTP

def _hash_otp(account_id, purpose, code):
    msg = f'{purpose}:{account_id}:{code}'.encode('utf-8')
    return hmac.new(
        str(settings.SECRET_KEY).encode('utf-8'), msg, hashlib.sha256,
    ).hexdigest()


def dummy_otp_work():
    """Comparable hashing work for unknown accounts (timing uniformity)."""
    _hash_otp(0, PURPOSE_PASSWORD_RESET, '000000')


def issue_and_send_otp(account, purpose, ip=None):
    """Issue a fresh code for purpose and email it.

    Returns True if a code was sent, False if the per-account resend
    cooldown suppressed re-issue (the previously issued code, if any,
    stays valid), or None if email delivery failed (code cleared,
    retry allowed immediately). Raises OtpRateLimited when the
    destination limit (3 per rolling hour across all purposes,
    accounts and IPs) or the global cap blocks dispatch; the
    previously issued code, if any, stays valid and no email is
    sent. The plaintext code never leaves this function except
    in the email itself; it is never returned to API callers.
    """
    from .otp_rate_limit import CHANNEL_EMAIL, reserve_otp_dispatch

    hash_f, expires_f, attempts_f, last_sent_f = _OTP_FIELDS[purpose]
    get_or_create_security(account)
    # Cooldown peek first: a suppressed resend must not burn
    # destination quota for an email that never sends.
    sec_peek = AccountSecurity.objects.get(account=account)
    last_sent = getattr(sec_peek, last_sent_f)
    if last_sent and timezone.now() - last_sent < OTP_RESEND_COOLDOWN:
        return False
    reservation = reserve_otp_dispatch(
        CHANNEL_EMAIL, account.email, purpose, ip=ip)
    with transaction.atomic():
        sec = (AccountSecurity.objects.select_for_update()
               .get(account=account))
        now = timezone.now()
        last_sent = getattr(sec, last_sent_f)
        if last_sent and now - last_sent < OTP_RESEND_COOLDOWN:
            reservation.release()
            return False
        code = f'{secrets.randbelow(1000000):06d}'
        setattr(sec, hash_f, _hash_otp(account.id, purpose, code))
        setattr(sec, expires_f, now + OTP_TTL)
        setattr(sec, attempts_f, 0)
        setattr(sec, last_sent_f, now)
        sec.save(update_fields=[hash_f, expires_f, attempts_f, last_sent_f,
                                'updated_at'])
    subject, body, heading, purpose_line, ignore_line = _OTP_EMAIL[purpose]
    html = _otp_html(heading, purpose_line, code, ignore_line)
    if not _send_email(account.email, subject, body.format(code=code),
                       html=html):
        # Delivery failed: refund the destination quota and clear
        # the code + cooldown so the user can retry immediately
        # instead of waiting out the resend window for a code that
        # never arrived.
        reservation.release()
        with transaction.atomic():
            sec = (AccountSecurity.objects.select_for_update()
                   .get(account=account))
            fields = _clear_otp(sec, purpose)
            setattr(sec, last_sent_f, None)
            sec.save(update_fields=fields + [last_sent_f, 'updated_at'])
        return None
    return True


def _clear_otp(sec, purpose):
    hash_f, expires_f, attempts_f, _ = _OTP_FIELDS[purpose]
    setattr(sec, hash_f, '')
    setattr(sec, expires_f, None)
    setattr(sec, attempts_f, 0)
    return [hash_f, expires_f, attempts_f]


def check_otp_locked(sec, account_id, purpose, code):
    """Check a code against a row-locked sec, counting wrong guesses.

    On success the stored hash is cleared in memory (caller saves as
    part of its transaction), making the code single-use atomically
    with whatever the caller does next. On failure the attempt counter
    is incremented in memory and the code invalidated once the limit
    is reached; the caller MUST save sec (even on failure) for the
    counter/lockout to persist. Returns (ok, update_fields).
    """
    hash_f, expires_f, attempts_f, _ = _OTP_FIELDS[purpose]
    stored = getattr(sec, hash_f)
    expires = getattr(sec, expires_f)
    code = str(code or '').strip()
    valid_format = len(code) == 6 and code.isdigit()
    if not stored or not expires or timezone.now() > expires:
        hmac.compare_digest(
            _hash_otp(account_id, purpose, code if valid_format else '000000'),
            _hash_otp(account_id, purpose, '000000'))
        fields = _clear_otp(sec, purpose) if stored else []
        return False, fields
    candidate = _hash_otp(account_id, purpose, code if valid_format else '')
    if valid_format and hmac.compare_digest(stored, candidate):
        return True, _clear_otp(sec, purpose)
    attempts = (getattr(sec, attempts_f) or 0) + 1
    if attempts >= OTP_MAX_ATTEMPTS:
        return False, _clear_otp(sec, purpose)
    setattr(sec, attempts_f, attempts)
    return False, [attempts_f]


def consume_otp(account, purpose, code):
    """Atomically verify + consume a code. Returns True on success."""
    get_or_create_security(account)
    with transaction.atomic():
        sec = (AccountSecurity.objects.select_for_update()
               .get(account=account))
        ok, fields = check_otp_locked(sec, account.id, purpose, code)
        if fields:
            sec.save(update_fields=fields + ['updated_at'])
        return ok


# ------------------------------------------------------- email / tokens

def _send_email(recipient, subject, message, html=None):
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', '') or 'noreply@goaling.us'
    try:
        email = EmailMultiAlternatives(
            subject=subject, body=message, from_email=from_email,
            to=[recipient])
        if html:
            email.attach_alternative(html, 'text/html')
        email.send(fail_silently=False)
        return True
    except Exception:
        # Delivery failure must not leak account existence via the API
        # response; log it so operators can see broken mail config.
        logger.exception('Failed to send email (%s)', subject)
        return False


def notify_password_changed(account):
    _send_email(
        account.email,
        'Your Goalign password was changed',
        'Your Goalign password was just changed and all existing '
        'sessions were signed out.\n\nIf this was not you, reset your '
        'password immediately and contact support.',
    )


def revoke_all_refresh_tokens(user):
    """Blacklist every outstanding refresh token for user.

    Access tokens are stateless and remain valid until they expire
    (30 minutes); refresh revocation stops them being renewed.
    """
    if user is None:
        return 0
    from rest_framework_simplejwt.token_blacklist.models import (
        BlacklistedToken, OutstandingToken,
    )
    count = 0
    for outstanding in OutstandingToken.objects.filter(user=user):
        _, created = BlacklistedToken.objects.get_or_create(token=outstanding)
        count += int(created)
    return count


# ------------------------------------------------------------ step-up

TOTP_ENROLMENT_MESSAGE = (
    'Authenticator app (2FA) enrolment is required before admin '
    'money actions. Sign in at admin.goaling.us with the admin '
    'account, open Mine, then Security, and enable two-factor '
    'authentication. The superadmin (gadwaytech) resolves to the '
    'same admin account, so one enrolment covers both hosts. '
    'There is no bypass: money actions stay blocked until '
    'enrolment is complete.')


def step_up_error(request, account, *, require_email_verified=False,
                  require_totp_enrolled=False):
    """Gate a sensitive action on email verification / TOTP step-up.

    Returns an error Response, or None if the action may proceed.
    For ordinary users TOTP is required (field: totp_code) only when
    the account has 2FA enabled. Admin money actions pass
    ``require_totp_enrolled=True``: an admin who has not enrolled an
    authenticator is blocked outright (code
    ``totp_enrollment_required``) instead of acting on a password
    alone, and an enrolled admin must present a fresh code.
    """
    sec = get_security(account)
    if require_totp_enrolled and not (sec and sec.totp_enabled):
        return Response(
            {'error': TOTP_ENROLMENT_MESSAGE,
             'code': 'totp_enrollment_required'},
            status=status.HTTP_403_FORBIDDEN,
        )
    if require_email_verified and not (sec and sec.email_verified):
        return Response(
            {'error': 'Verify your email address before withdrawing. '
                      'Use the security panel on your profile to '
                      'request a verification code.',
             'code': 'email_verification_required'},
            status=status.HTTP_403_FORBIDDEN,
        )
    if sec and sec.totp_enabled:
        code = (request.data.get('totp_code')
                or request.data.get('totpCode') or '')
        if not str(code).strip():
            return Response(
                {'error': 'Enter the 6-digit code from your '
                          'authenticator app to continue.',
                 'code': 'totp_required'},
                status=status.HTTP_403_FORBIDDEN,
            )
        get_or_create_security(account)
        with transaction.atomic():
            locked = (AccountSecurity.objects.select_for_update()
                      .get(account=account))
            ok = check_totp(locked, code)
        if not ok:
            return Response(
                {'error': 'Invalid authenticator code.',
                 'code': 'totp_invalid'},
                status=status.HTTP_403_FORBIDDEN,
            )
    return None


def serialize_security(sec, account):
    return {
        'email': account.email,
        'is_admin': bool(account.is_admin),
        'email_verified': bool(sec.email_verified),
        'email_verified_at': sec.email_verified_at.isoformat() if sec.email_verified_at else None,
        'totp_enabled': bool(sec.totp_enabled),
        'totp_enabled_at': sec.totp_enabled_at.isoformat() if sec.totp_enabled_at else None,
    }
