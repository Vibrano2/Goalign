"""Shared test fixtures: mandatory admin TOTP enrolment."""
import time

from .models import AccountSecurity
from .verification import _totp_at

TEST_TOTP_SECRET = 'JBSWY3DPEHPK3PXP'


def enrol_totp(account_id):
    AccountSecurity.objects.update_or_create(
        account_id=account_id,
        defaults={'email_verified': True, 'totp_enabled': True,
                  'totp_secret': TEST_TOTP_SECRET,
                  'totp_failed_attempts': 0,
                  'totp_locked_until': None})


def totp_code():
    return _totp_at(TEST_TOTP_SECRET, int(time.time()) // 30)
