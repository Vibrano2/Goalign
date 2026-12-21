from decimal import Decimal
import logging

from django.conf import settings

from apps.wallets.models import Balance

logger = logging.getLogger(__name__)


def mock_finance_enabled():
    """Paper-trading/mock money features are opt-in per environment and
    must never run in production (production settings also refuse to
    start with the flag on)."""
    return bool(getattr(settings, 'ENABLE_MOCK_FINANCE', False))


def ensure_starter_balances(user_id):
    """Initialize starter paper-trading balances for new users.

    No-op unless mock finance is enabled, so production accounts start
    at zero instead of receiving fabricated funds.
    """
    if not mock_finance_enabled():
        return
    starter_assets = [
        ('USDT', Decimal('10000.00000000')),
        ('BTC', Decimal('0.50000000')),
        ('ETH', Decimal('5.00000000')),
        ('SOL', Decimal('20.00000000')),
    ]
    for asset, default_total in starter_assets:
        Balance.objects.get_or_create(
            user_id=user_id,
            asset=asset,
            account_type='spot',
            defaults={
                'total': default_total,
                'available': default_total,
                'locked': Decimal('0.00000000'),
            },
        )
