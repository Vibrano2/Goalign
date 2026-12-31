"""Mine/VIP member services (2026-12-29).

One place for the V1-V8 package catalogue, referral codes, the safe
(fund) password check with lockout, paid-VIP expiry, and the real
Mine-page stats. Prices/limits/validity are the owner-supplied
screenshot values.

Transfer limits + referral rewards (owner defaults 2026-12-31):
internal USDT transfers (spot/futures/earn) count toward the daily
and monthly package limits, UTC calendar reset, VIP0 is $100/day
and $1,000/month. Other assets are not counted (no reliable USD
valuation is wired into the transfer path, so the rule is USDT-only
and stated in the UI). Referrer earns 10% of a referred user's VIP
package price in USDT spot, one level, reversed on refund.
"""
import secrets
from datetime import datetime, time, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.contrib.auth.hashers import check_password
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from .models import MemberProfile, ReferralReward, VipActivation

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

# VIP0 (no package): owner default 2026-12-31.
VIP0_DAILY_LIMIT = Decimal('100')
VIP0_MONTHLY_LIMIT = Decimal('1000')

# Referrer share of a referred user's VIP package price.
REFERRAL_REWARD_RATE = Decimal('0.10')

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


def transfer_limits(level):
    """(daily, monthly) USDT internal-transfer limits for a level.
    Admin-granted VIP uses its level's package limits; expired paid
    VIP has already fallen to level 0 via apply_vip_expiry."""
    level = max(0, min(int(level or 0), 8))
    if level in VIP_PACKAGES:
        _price, daily, monthly, _validity = VIP_PACKAGES[level]
        return daily, monthly
    return VIP0_DAILY_LIMIT, VIP0_MONTHLY_LIMIT


def _utc_window_starts(now=None):
    now = now or timezone.now()
    now_utc = now.astimezone(dt_timezone.utc)
    day_start = datetime.combine(
        now_utc.date(), time.min, tzinfo=dt_timezone.utc)
    month_start = day_start.replace(day=1)
    return day_start, month_start


def transfer_usage_usdt(account, now=None):
    """USDT internal transfers already made today / this month (UTC),
    from the double-entry ledger debit side. Replays of an
    idempotent transfer post no new ledger row, so they never
    double-count."""
    from apps.ledger.models import LedgerEntry
    day_start, month_start = _utc_window_starts(now)
    base = LedgerEntry.objects.filter(
        user_id=account.id, asset='USDT', direction='debit',
        ledger_transaction__transaction_type='INTERNAL_ACCOUNT_TRANSFER',
        ledger_transaction__created_at__gte=month_start)
    monthly = base.aggregate(total=Sum('amount'))['total'] or Decimal('0')
    daily = base.filter(
        ledger_transaction__created_at__gte=day_start).aggregate(
            total=Sum('amount'))['total'] or Decimal('0')
    return daily, monthly


def transfer_limit_state(account, now=None):
    daily_limit, monthly_limit = transfer_limits(account.vip_level)
    daily_used, monthly_used = transfer_usage_usdt(account, now=now)
    return {
        'asset': 'USDT',
        'daily_limit': daily_limit,
        'monthly_limit': monthly_limit,
        'daily_used': daily_used,
        'monthly_used': monthly_used,
        'daily_remaining': max(Decimal('0'), daily_limit - daily_used),
        'monthly_remaining': max(
            Decimal('0'), monthly_limit - monthly_used),
    }


class TransferLimitExceeded(Exception):
    def __init__(self, state):
        self.state = state
        super().__init__('Transfer limit exceeded.')


def enforce_transfer_limit(account, asset, amount, now=None):
    """Raise TransferLimitExceeded if a USDT internal transfer would
    pass the daily or monthly limit. No partial transfers.

    Race safety: caller must hold the account's MemberProfile row
    lock (select_for_update) inside the same transaction as the
    ledger post, so concurrent transfers for one account serialize
    and usage re-reads include every committed predecessor.
    Non-USDT assets are not counted (USDT-only rule, see module
    docstring) and always pass.
    """
    if str(asset).upper() != 'USDT':
        return None
    state = transfer_limit_state(account, now=now)
    if (amount > state['daily_remaining']
            or amount > state['monthly_remaining']):
        raise TransferLimitExceeded(state)
    return state


def total_rewards_usdt(account):
    """Net referral rewards actually paid (reversed excluded)."""
    total = ReferralReward.objects.filter(
        referrer=account, status=ReferralReward.STATUS_PAID).aggregate(
            total=Sum('amount_usdt'))['total']
    return total or Decimal('0')


def pay_referral_reward(activation):
    """Pay the referrer 10% of the package price, USDT spot, inside
    the caller's transaction. Returns the reward or None (no
    referrer, or self-referral). Idempotent per activation: the
    OneToOne row plus a deterministic ledger reference mean a retry
    returns the original reward and never pays twice."""
    profile = MemberProfile.objects.filter(
        account_id=activation.account_id).first()
    if profile is None or not profile.referred_by_id:
        return None
    if profile.referred_by_id == activation.account_id:
        return None
    existing = ReferralReward.objects.filter(
        activation=activation).first()
    if existing is not None:
        return existing
    amount = (activation.price_usdt * REFERRAL_REWARD_RATE).quantize(
        Decimal('0.00000001'))
    if amount <= 0:
        return None
    from apps.ledger.services import post_ledger_transaction
    reference = f'REFERRAL_REWARD_{activation.id}'
    post_ledger_transaction(
        reference_id=reference,
        transaction_type='REFERRAL_REWARD',
        description=(
            f'Referral reward: 10% of VIP{activation.level} package'),
        entries=[
            {'user': None, 'account_type': 'system_referral_rewards',
             'asset': 'USDT', 'direction': 'debit', 'amount': amount},
            {'user': profile.referred_by, 'account_type': 'spot',
             'asset': 'USDT', 'direction': 'credit', 'amount': amount},
        ],
    )
    return ReferralReward.objects.create(
        activation=activation,
        referrer_id=profile.referred_by_id,
        referred_id=activation.account_id,
        amount_usdt=amount,
        status=ReferralReward.STATUS_PAID,
        ledger_reference=reference,
    )


def reverse_referral_reward(activation, reason=''):
    """Reverse a paid reward when its activation is refunded.
    Debits the referrer's USDT spot back to the system expense
    account. Idempotent: an already-reversed (or absent) reward is
    returned unchanged. Raises InsufficientFunds if the referrer no
    longer holds the USDT, so an admin sees the block instead of a
    silent negative balance."""
    with transaction.atomic():
        reward = (ReferralReward.objects.select_for_update()
                  .filter(activation=activation).first())
        if reward is None or reward.status == ReferralReward.STATUS_REVERSED:
            return reward
        from apps.ledger.services import post_ledger_transaction
        reference = f'REFERRAL_REWARD_REVERSAL_{activation.id}'
        post_ledger_transaction(
            reference_id=reference,
            transaction_type='REFERRAL_REWARD_REVERSAL',
            description='Referral reward reversed: VIP package refunded',
            entries=[
                {'user': reward.referrer, 'account_type': 'spot',
                 'asset': 'USDT', 'direction': 'debit',
                 'amount': reward.amount_usdt},
                {'user': None,
                 'account_type': 'system_referral_rewards',
                 'asset': 'USDT', 'direction': 'credit',
                 'amount': reward.amount_usdt},
            ],
        )
        reward.status = ReferralReward.STATUS_REVERSED
        reward.reversal_reference = reference
        reward.reversal_reason = str(reason or '')[:255]
        reward.reversed_at = timezone.now()
        reward.save(update_fields=[
            'status', 'reversal_reference', 'reversal_reason',
            'reversed_at'])
        return reward


def vip_status_payload(account):
    """Full Mine/VIP status. Keeps legacy vip_level/taker_fee_rate."""
    account = apply_vip_expiry(account)
    profile = ensure_member_profile(account)
    level = max(0, min(int(account.vip_level or 0), 8))
    usage = transfer_limit_state(account)
    return {
        'vip_level': level,
        'taker_fee_rate': str(VIP_TAKER_FEES[level]),
        'vip_source': profile.vip_source or 'admin' if level else '',
        'vip_expires_at': (profile.vip_expires_at.isoformat()
                           if profile.vip_expires_at else None),
        'referral_code': profile.referral_code,
        'has_safe_password': bool(profile.safe_password_hash),
        'usdt_spot_available': str(usdt_spot_available(account)),
        'daily_transfer_limit': str(usage['daily_limit']),
        'monthly_transfer_limit': str(usage['monthly_limit']),
        # Enforced on internal USDT transfers, UTC calendar reset.
        # Other assets are not counted.
        'transfer_usage': {
            'asset': 'USDT',
            'daily_used': str(usage['daily_used']),
            'monthly_used': str(usage['monthly_used']),
            'daily_remaining': str(usage['daily_remaining']),
            'monthly_remaining': str(usage['monthly_remaining']),
            'resets': 'UTC',
        },
        'packages': [package_payload(lvl) for lvl in sorted(VIP_PACKAGES)],
        'total_earnings_usdt': str(total_earnings_usdt(account)),
        'total_rewards_usdt': str(total_rewards_usdt(account)),
        'referral_reward_rate': str(REFERRAL_REWARD_RATE),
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
