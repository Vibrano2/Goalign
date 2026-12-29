"""Shared writer for the admin audit log.

Every admin surface (React back-office API, Django-admin custom
actions, Django-admin change forms) records through
``record_admin_action`` so actor/target/IP capture and secret
scrubbing stay identical. Call it inside the same DB transaction as
the action itself so the entry and the change commit or roll back
together.
"""
import ipaddress
import uuid
from datetime import date, datetime
from decimal import Decimal

from apps.audit.models import AuditLog

# Action names (kept stable; the dashboard filter uses these).
ADMIN_FUND_USER = 'ADMIN_FUND_USER'
ADMIN_VIP_CHANGE = 'ADMIN_VIP_CHANGE'
VIP_PURCHASED = 'VIP_PURCHASED'
KYC_APPROVED = 'KYC_APPROVED'
KYC_REJECTED = 'KYC_REJECTED'
KYC_STATUS_CHANGED = 'KYC_STATUS_CHANGED'
KYC_APPLICATION_VIEWED = 'KYC_APPLICATION_VIEWED'
WITHDRAWAL_APPROVED = 'WITHDRAWAL_APPROVED'
WITHDRAWAL_REJECTED = 'WITHDRAWAL_REJECTED'
WITHDRAWAL_STATUS_CHANGED = 'WITHDRAWAL_STATUS_CHANGED'

# Metadata keys containing any of these fragments are dropped, so a
# caller can never accidentally log a credential or a KYC document.
_SENSITIVE_KEY_FRAGMENTS = (
    'password', 'passwd', 'token', 'secret', 'authorization',
    'api_key', 'apikey', 'private_key', 'credential', 'cookie',
    'session', 'id_document', 'document_base64', 'base64',
    'password_hash',
)

_MAX_STRING = 500


def sanitize_metadata(value):
    """Return a JSON-safe copy with sensitive keys removed."""
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            key_str = str(key)
            if any(fragment in key_str.lower() for fragment in _SENSITIVE_KEY_FRAGMENTS):
                continue
            cleaned[key_str] = sanitize_metadata(item)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [sanitize_metadata(item) for item in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, str):
        return value[:_MAX_STRING]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:_MAX_STRING]


def _client_ip(request):
    # REMOTE_ADDR only: there is no trusted-proxy configuration, so
    # X-Forwarded-For would be client-spoofable.
    raw = (getattr(request, 'META', None) or {}).get('REMOTE_ADDR')
    if not raw:
        return None
    try:
        return str(ipaddress.ip_address(str(raw).strip()))
    except ValueError:
        return None


def _actor_account(request):
    try:
        from apps.authentication.identity import get_request_account

        return get_request_account(request)
    except Exception:
        return None


def record_admin_action(request, action, target_type, target_identifier,
                        target_account=None, metadata=None):
    """Write one audit entry for ``action`` performed via ``request``.

    ``target_account`` is the affected GoalignAccount (or its id) when
    the action targets a user; its id/email are denormalized so the
    log stays readable and filterable after account changes.
    """
    user = getattr(request, 'user', None)
    actor = user if (user is not None and getattr(user, 'is_authenticated', False)) else None
    actor_account = _actor_account(request) if actor is not None else None

    target_account_id = None
    target_email = None
    if target_account is not None:
        if isinstance(target_account, int):
            target_account_id = target_account
        else:
            target_account_id = getattr(target_account, 'id', None)
            target_email = getattr(target_account, 'email', None)

    details = dict(metadata or {})
    if actor is not None:
        details.setdefault('actor_username', actor.get_username())
        if getattr(actor, 'email', None):
            details.setdefault('actor_email', actor.email)
    if actor_account is not None:
        details.setdefault('actor_account_email', actor_account.email)
    if target_email:
        details.setdefault('target_email', target_email)

    meta = getattr(request, 'META', None) or {}
    request_id = str(meta.get('HTTP_X_REQUEST_ID') or '')[:64] or None

    return AuditLog.objects.create(
        actor=actor,
        actor_account_id=actor_account.id if actor_account is not None else None,
        action=action,
        target_type=target_type,
        target_identifier=str(target_identifier)[:255],
        target_account_id=target_account_id,
        request_id=request_id,
        ip_address=_client_ip(request),
        user_agent=str(meta.get('HTTP_USER_AGENT') or '')[:512],
        metadata=sanitize_metadata(details),
    )


def kyc_action_name(new_status):
    if new_status == 'verified':
        return KYC_APPROVED
    if new_status == 'rejected':
        return KYC_REJECTED
    return KYC_STATUS_CHANGED


def withdrawal_action_name(new_status):
    if new_status == 'completed':
        return WITHDRAWAL_APPROVED
    if new_status == 'rejected':
        return WITHDRAWAL_REJECTED
    return WITHDRAWAL_STATUS_CHANGED
