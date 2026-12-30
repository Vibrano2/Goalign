"""Destination-based OTP dispatch rate limiting (owner spec 2026-12-30).

The security boundary is the normalized destination (email today,
phone E.164 when an SMS channel exists), never the IP, account,
session or device. Max 3 dispatches per destination per rolling
60 minutes across ALL purposes and accounts, plus a generous global
hourly cap. Reservations are recorded in Postgres under advisory
transaction locks, so the limit holds across backend instances and
concurrent requests cannot race past it. The check runs before any
email/SMS provider call; a blocked request never reaches the
provider, and a failed provider send releases the reservation so it
does not burn the user's quota.

Only HMAC hashes of destinations/IPs are stored or logged.
"""
import hashlib
import hmac
import logging
import math
import os
import re
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import connection, transaction
from django.utils import timezone

from .models import OtpDispatchEvent

logger = logging.getLogger(__name__)

CHANNEL_EMAIL = 'email'
CHANNEL_PHONE = 'phone'

DESTINATION_LIMIT = 3
WINDOW = timedelta(minutes=60)
# Global dispatch cap per rolling hour, all destinations. Generous by
# default so launch bursts are not throttled; tune via env.
GLOBAL_LIMIT_ENV = 'OTP_GLOBAL_HOURLY_LIMIT'
GLOBAL_LIMIT_DEFAULT = 300


class OtpRateLimited(Exception):
    """Raised when a dispatch reservation is refused."""

    def __init__(self, *, code, message, retry_after):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retry_after = max(1, int(retry_after))

    def as_dict(self):
        return {
            'success': False,
            'code': self.code,
            'message': self.message,
            'retry_after': self.retry_after,
        }


# --------------------------------------------------------- normalization

def normalize_email(email):
    """Canonical destination form: trimmed, lowercased.

    Plus-addressing is deliberately NOT stripped: user+tag@x and
    user@x are different accounts here, and silently merging them
    would let one account burn another's quota.
    """
    normalized = str(email or '').strip().lower()
    validate_email(normalized)
    return normalized


_PHONE_STRIP = re.compile(r'[\s\-().]')
_PHONE_E164 = re.compile(r'^\+[1-9]\d{7,14}$')


def normalize_phone_e164(raw, default_country_code=None):
    """Normalize a phone number to E.164 (+<country><number>).

    Accepts formatting variants: spaces, dashes, parentheses, dots,
    a leading 00 international prefix, or a national number with a
    leading 0 when default_country_code (digits, no +) is supplied.
    Raises ValueError for anything that is not a plausible E.164
    number. No SMS channel exists yet; this is the tested seam the
    future SMS sender must use so format variants share one counter.
    """
    value = _PHONE_STRIP.sub('', str(raw or '').strip())
    if value.startswith('00'):
        value = '+' + value[2:]
    elif not value.startswith('+') and default_country_code:
        cc = str(default_country_code).lstrip('+')
        if value.startswith('0'):
            value = '+' + cc + value[1:]
        elif value.isdigit():
            value = '+' + cc + value
    if not _PHONE_E164.match(value):
        raise ValueError(f'Not a valid E.164 phone number: {raw!r}')
    return value


def normalize_destination(channel, destination, **kwargs):
    if channel == CHANNEL_EMAIL:
        return normalize_email(destination)
    if channel == CHANNEL_PHONE:
        return normalize_phone_e164(destination, **kwargs)
    raise ValueError(f'Unknown OTP channel: {channel!r}')


def _hash(value):
    return hmac.new(
        str(settings.SECRET_KEY).encode('utf-8'),
        value.encode('utf-8'), hashlib.sha256,
    ).hexdigest()


def identifier_hash(channel, normalized_destination):
    return _hash(f'otp-destination:{channel}:{normalized_destination}')


def _ip_hash(ip):
    return _hash(f'otp-ip:{ip}') if ip else ''


# ------------------------------------------------------------- reserving

def _global_limit():
    try:
        return max(1, int(os.environ.get(
            GLOBAL_LIMIT_ENV, GLOBAL_LIMIT_DEFAULT)))
    except (TypeError, ValueError):
        return GLOBAL_LIMIT_DEFAULT


def _advisory_lock(cursor, key_material):
    """Postgres advisory xact lock; no-op on other vendors.

    Production and tests run Postgres (Neon / pgserver), where this
    serializes reservations per destination (and globally) across
    instances. On SQLite the surrounding transaction still applies;
    the cross-instance guarantee is a Postgres property.
    """
    if connection.vendor != 'postgresql':
        return
    key = int.from_bytes(
        hashlib.sha256(key_material.encode('utf-8')).digest()[:8],
        'big', signed=True)
    cursor.execute('SELECT pg_advisory_xact_lock(%s)', [key])


def _retry_after(oldest_created_at, now):
    # Cap at the window: under lock contention the oldest event can
    # be stamped after `now` was captured.
    return min(int(WINDOW.total_seconds()), max(1, math.ceil(
        (oldest_created_at + WINDOW - now).total_seconds())))


class OtpReservation:
    """A recorded dispatch slot. release() refunds it on send failure."""

    def __init__(self, event_id):
        self.event_id = event_id

    def release(self):
        if self.event_id is not None:
            OtpDispatchEvent.objects.filter(pk=self.event_id).delete()
            self.event_id = None


def reserve_otp_dispatch(channel, destination, purpose, ip=None, **norm_kwargs):
    """Atomically check limits and record one dispatch for destination.

    Raises OtpRateLimited (destination or global) before any provider
    call. Returns an OtpReservation; call release() if the provider
    send then fails. Raises ValidationError/ValueError for a
    destination that cannot be normalized.
    """
    normalized = normalize_destination(channel, destination, **norm_kwargs)
    ident = identifier_hash(channel, normalized)
    now = timezone.now()
    window_start = now - WINDOW

    with transaction.atomic():
        with connection.cursor() as cursor:
            # Lock order is always destination then global.
            _advisory_lock(cursor, f'otp-destination:{ident}')
            _advisory_lock(cursor, 'otp-global')

        # Opportunistic bounded cleanup for this destination only.
        OtpDispatchEvent.objects.filter(
            identifier_hash=ident, created_at__lte=window_start,
        ).delete()

        recent = list(
            OtpDispatchEvent.objects.filter(
                identifier_hash=ident, created_at__gt=window_start,
            ).order_by('created_at').values_list('created_at', flat=True))
        if len(recent) >= DESTINATION_LIMIT:
            retry = _retry_after(recent[0], now)
            logger.warning(
                'OTP dispatch blocked destination=%s channel=%s '
                'purpose=%s ip=%s retry_after=%s',
                ident[:12], channel, purpose, _ip_hash(ip)[:12], retry)
            if channel == CHANNEL_PHONE:
                raise OtpRateLimited(
                    code='OTP_PHONE_RATE_LIMIT',
                    message='Too many verification requests for this '
                            'phone number. Please try again later.',
                    retry_after=retry)
            raise OtpRateLimited(
                code='OTP_DESTINATION_RATE_LIMIT',
                message='Too many verification requests for this '
                        'email address. Please try again later.',
                retry_after=retry)

        global_limit = _global_limit()
        global_recent = list(
            OtpDispatchEvent.objects.filter(created_at__gt=window_start)
            .order_by('created_at')
            .values_list('created_at', flat=True)[:global_limit])
        if len(global_recent) >= global_limit:
            retry = _retry_after(global_recent[0], now)
            logger.warning(
                'OTP dispatch blocked global cap channel=%s purpose=%s '
                'retry_after=%s', channel, purpose, retry)
            raise OtpRateLimited(
                code='OTP_GLOBAL_RATE_LIMIT',
                message='Too many verification requests. '
                        'Please try again later.',
                retry_after=retry)

        event = OtpDispatchEvent.objects.create(
            channel=channel, purpose=purpose,
            identifier_hash=ident, ip_hash=_ip_hash(ip))
    return OtpReservation(event.pk)
