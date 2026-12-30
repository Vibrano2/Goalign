"""Disposable-email domain block for registration only.

Data: ``data/disposable_email_blocklist.conf`` (12,730 domains,
snapshot 2026-12-30) vendored from
https://github.com/disposable-email-domains/disposable-email-domains
Licence: CC0 1.0 (public domain; commercial use, no attribution
required). Refresh monthly by replacing the file from upstream;
entries are second-level domains, so matching walks parent domains
(``inbox.mailinator.com`` matches ``mailinator.com``;
``xmailinator.com`` does not).

Local check only: no network call, the email address never leaves
the server. Applied at register only; login, password reset and
existing accounts are unaffected.

Override: ``DISPOSABLE_EMAIL_ALLOWLIST`` env, comma-separated domains
that are always allowed (exact domain or any parent match), for
false positives. ``DISPOSABLE_EMAIL_BLOCK_ENABLED=false`` disables
the block entirely (default enabled).
"""
import os
from functools import lru_cache
from pathlib import Path

_DATA_FILE = Path(__file__).resolve().parent / 'data' / \
    'disposable_email_blocklist.conf'


@lru_cache(maxsize=1)
def _blocklist():
    try:
        lines = _DATA_FILE.read_text(encoding='utf-8').splitlines()
    except OSError:
        # Missing data file must not break registration; the OTP
        # check still proves mailbox control. Fail open, loudly in
        # tests via blocklist_size().
        return frozenset()
    return frozenset(
        line.strip().lower().rstrip('.') for line in lines
        if line.strip() and not line.strip().startswith('#'))


def blocklist_size():
    return len(_blocklist())


def _allowlist():
    raw = os.environ.get('DISPOSABLE_EMAIL_ALLOWLIST', '')
    return {part.strip().lower().rstrip('.')
            for part in raw.split(',') if part.strip()}


def _parent_domains(domain):
    labels = domain.split('.')
    for index in range(len(labels) - 1):
        yield '.'.join(labels[index:])


def email_domain(email):
    value = str(email or '').strip().lower()
    if '@' not in value:
        return ''
    return value.rsplit('@', 1)[1].strip().rstrip('.')


def is_disposable_email(email):
    """True if the email domain (or a parent) is disposable-listed."""
    if os.environ.get('DISPOSABLE_EMAIL_BLOCK_ENABLED', 'true') \
            .strip().lower() in ('false', '0', 'no', 'off'):
        return False
    domain = email_domain(email)
    if not domain or '.' not in domain:
        return False
    parents = list(_parent_domains(domain))
    allowlist = _allowlist()
    if any(parent in allowlist for parent in parents):
        return False
    blocklist = _blocklist()
    return any(parent in blocklist for parent in parents)
