"""Mine/VIP member services (2026-12-29).

One place for the V1-V8 package catalogue, referral codes, the safe
(fund) password check with lockout, paid-VIP expiry, and the real
Mine-page stats. Prices/limits/validity are the owner-supplied
screenshot values; transfer limits are display-only this phase.
"""
import secrets
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.hashers import check_password
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from .models import MemberProfile, VipActivation

# level: (price_usdt, daily_limit, monthly_limit, validity_days)
VIP_PACKAGES = {
    1: (Decimal('50'), Decimal('10'), Decimal('30'), 60),
    2: (Decimal('500'), Decimal('100'), Decimal('3000'), 60),
    3: (Decimal('3000'), Decimal('30000'), Decimal('450000'), 90),
    4: (Decimal('5000'), Decimal('80000'), Decimal('950000'), 90),
    5: (Decimal('10000'), Decimal('150000'), Decimal('2500000'), 365),
    6: (Decimal('50000'), Decimal('300000'), Decimal('4500000'), 365),
    7: (Decimal('100000'), Decimal('500000'), Decimal('8000000'), 365),
    8: (Decimal('300000'), Decimal('1000000'), Decimal('20000000'), 365),
}

# Taker fee per level 0-8 (levels 6-8 keep the 0.02% floor).
VIP_TAKER_FEES = [
    Decimal('0.0010'), Decimal('0.0009'), Decimal('0.0008'),
    Decimal('0.0006'), Decimal('0.0004'), Decimal('0.0002'),
    Decimal('0.0002'), Decimal('0.0002'), Decimal('0.0002'),
]

SAFE_MAX_ATTEMPTS = 5
SAFE_LOCKOUT = timedelta(minutes=15)


def _new_referral_code():
    return 'M' + ''.join(secrets.choice('0123456789') for _ in range(7))


def ensure_member_profile(account, referred_by=None):
    """Return the account's MemberProfile, creating it (with a unique
    referral code) on first use. Existing accounts get theirs lazily."""
    profile = MemberProfile.objects.filter(account=account).first()
    if profile is not None:
        return profile
    for _ in range(20):
        try:
            with transaction.atomic():
                return MemberProfile.objects.create(
                    account=account,
                    referral_code=_new_referral_code(),
                    referred_by=referred_by,
                )
        except IntegrityError:
            existing = MemberProfile.objects.filter(account=account).first()
            if existing is not None:
                return existing
            # Referral-code collision: retry with a fresh code.
    raise IntegrityError('Could not allocate a unique referral code.')


def find_referrer(referral_code):
    """Account owning `referral_code`, or None. Case-insensitive."""
    code = str(referral_code or '').strip().upper()
    if not code:
        return None
    profile = (MemberProfile.objects.select_related('account')
               .filter(referral_code__iexact=code).first())
    return profile.account if profile else None


def apply_vip_expiry(account, now=None):
    """Lazy downgrade: a paid activation past expiry drops VIP to 0.

    Admin-granted VIP (vip_source != 'activation', no expiry) is never
    touched. Returns the (possibly updated) account.
    """
    now = now or timezone.now()
    profile = MemberProfile.objects.filter(account=account).first()
    if (profile is None or profile.vip_source != 'activation'
            or profile.vip_expires_at is None
            or profile.vip_expires_at > now):
        return account
    with transaction.atomic():
        locked = (MemberProfile.objects.select_for_update()
                  .get(pk=profile.pk))
        if (locked.vip_source != 'activation'
                or locked.vip_expires_at is None
                or locked.vip_expires_at > now):
            return account
        VipActivation.objects.filter(
            account=account, status=VipActivation.STATUS_ACTIVE,
            expires_at__lte=now).update(status=VipActivation.STATUS_EXPIRED)
        locked.vip_source = ''
        locked.vip_expires_at = None
        locked.save(update_fields=['vip_source', 'vip_expires_at',
                                   'updated_at'])
        if account.vip_level:
            account.vip_level = 0
            account.save(update_fields=['vip_level', 'updated_at'])
    return account


def expire_due_vip_activations(now=None):
    """Cron entry point: downgrade every expired paid VIP. Returns
    the number of accounts downgraded."""
    now = now or timezone.now()
    account_ids = list(
        MemberProfile.objects.filter(
            vip_source='activation', vip_expires_at__lte=now)
        .values_list('account_id', flat=True))
    from .models import GoalignAccount
    count = 0
    for account in GoalignAccount.objects.filter(id__in=account_ids):
        before = account.vip_level
        apply_vip_expiry(account, now=now)
        if before and not account.vip_level:
            count += 1
    return count


def check_safe_password(profile, raw):
    """Verify the safe password with per-account lockout.

    Returns (ok, error_code) where error_code is None, 'not_set',
    'locked' or 'invalid'. The profile row is re-read under
    SELECT FOR UPDATE so concurrent guesses cannot lose attempt
    increments (a stale in-memory copy previously reset the
    counter). Existing safe passwords set under the old 6-char
    minimum keep working: strength rules apply only when setting
    a new one.
    """
    with transaction.atomic():
        locked = (MemberProfile.objects.select_for_update()
                  .filter(pk=profile.pk).first())
        if locked is None or not locked.safe_password_hash:
            return False, 'not_set'
        now = timezone.now()
        if locked.safe_locked_until and locked.safe_locked_until > now:
            return False, 'locked'
        if isinstance(raw, str) and raw and check_password(
                raw, locked.safe_password_hash):
            if locked.safe_failed_attempts or locked.safe_locked_until:
                locked.safe_failed_attempts = 0
                locked.safe_locked_until = None
                locked.save(update_fields=[
                    'safe_failed_attempts', 'safe_locked_until',
                    'updated_at'])
            profile.safe_failed_attempts = locked.safe_failed_attempts
            profile.safe_locked_until = locked.safe_locked_until
            return True, None
        locked.safe_failed_attempts = (
            locked.safe_failed_attempts or 0) + 1
        if locked.safe_failed_attempts >= SAFE_MAX_ATTEMPTS:
            locked.safe_locked_until = now + SAFE_LOCKOUT
            locked.safe_failed_attempts = 0
            locked.save(update_fields=[
                'safe_failed_attempts', 'safe_locked_until',
                'updated_at'])
            profile.safe_failed_attempts = locked.safe_failed_attempts
            profile.safe_locked_until = locked.safe_locked_until
            return False, 'locked'
        locked.save(update_fields=[
            'safe_failed_attempts', 'updated_at'])
        profile.safe_failed_attempts = locked.safe_failed_attempts
        return False, 'invalid'


def package_payload(level):
    price, daily, monthly, validity = VIP_PACKAGES[level]
    return {
        'level': level,
        'price_usdt': str(price),
        'daily_transfer_limit': str(daily),
        'monthly_transfer_limit': str(monthly),
        'validity_days': validity,
        'taker_fee_rate': str(VIP_TAKER_FEES[level]),
    }


def usdt_spot_available(account):
    from apps.wallets.models import Balance
    row = Balance.objects.filter(
        user_id=account.id, asset='USDT', account_type='spot').first()
    return row.available if row else Decimal('0')


def total_earnings_usdt(account):
    """Real credited earnings: stake yield + futures close profit,
    USDT only, from the double-entry ledger. 0 when none."""
    from apps.ledger.models import LedgerEntry
    total = LedgerEntry.objects.filter(
        user_id=account.id, asset='USDT', direction='credit',
        ledger_transaction__transaction_type__in=(
            'STAKE_YIELD', 'FUTURES_CLOSE_PROFIT'),
    ).aggregate(total=Sum('amount'))['total']
    return total or Decimal('0')


def vip_status_payload(account):
    """Full Mine/VIP status. Keeps legacy vip_level/taker_fee_rate."""
    account = apply_vip_expiry(account)
    profile = ensure_member_profile(account)
    level = max(0, min(int(account.vip_level or 0), 8))
    current = package_payload(level) if level in VIP_PACKAGES else None
    return {
        'vip_level': level,
        'taker_fee_rate': str(VIP_TAKER_FEES[level]),
        'vip_source': profile.vip_source or 'admin' if level else '',
        'vip_expires_at': (profile.vip_expires_at.isoformat()
                           if profile.vip_expires_at else None),
        'referral_code': profile.referral_code,
        'has_safe_password': bool(profile.safe_password_hash),
        'usdt_spot_available': str(usdt_spot_available(account)),
        'daily_transfer_limit': (current['daily_transfer_limit']
                                 if current else None),
        'monthly_transfer_limit': (current['monthly_transfer_limit']
                                   if current else None),
        'packages': [package_payload(lvl) for lvl in sorted(VIP_PACKAGES)],
        # Mine stats with a real source. Rewards have no system yet,
        # so the honest value is 0.
        'total_earnings_usdt': str(total_earnings_usdt(account)),
        'total_rewards_usdt': '0',
        'team_count': MemberProfile.objects.filter(
            referred_by=account).count(),
    }


def mask_email(email):
    email = str(email or '')
    if '@' not in email:
        return email
    local, domain = email.split('@', 1)
    shown = local[:2] if len(local) > 2 else local[:1]
    return f'{shown}***@{domain}'
