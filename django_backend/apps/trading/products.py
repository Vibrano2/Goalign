"""Server-side product definitions for simulated finance.

There is no real pricing feed, matching engine, or yield reserve
behind spot/futures/options/copy/earn/invest: prices and APYs here
are paper-trading constants. Every endpoint that settles against
them is gated behind ENABLE_MOCK_FINANCE (see ``mock_finance_gate``)
so production fails closed instead of minting withdrawable balance
(audit v2 C2/C3/H6/M3). Closing/cancelling/redeeming principal for
positions that already exist stays available in production; only
simulated profit/yield is withheld there.
"""
from decimal import Decimal, ROUND_DOWN

from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from apps.authentication.services import mock_finance_enabled

# The only spot pairs the platform lists. Base/quote come from this
# table, never from string-splitting a client-supplied symbol, and
# there is no default price for anything else (audit C2: selling an
# invented symbol at a hardcoded 100 minted USDT).
SPOT_PAIRS = {
    'BTCUSDT': ('BTC', 'USDT', Decimal('68500.00')),
    'ETHUSDT': ('ETH', 'USDT', Decimal('3650.00')),
    'SOLUSDT': ('SOL', 'USDT', Decimal('180.00')),
    'DOGEUSDT': ('DOGE', 'USDT', Decimal('0.16')),
    'XRPUSDT': ('XRP', 'USDT', Decimal('0.58')),
}


def paper_price(symbol):
    """Paper price for a listed pair, or None if not listed."""
    pair = SPOT_PAIRS.get(str(symbol or '').upper())
    return pair[2] if pair else None


def mock_finance_gate(feature='This feature'):
    """503 response when simulated finance is disabled, else None."""
    if mock_finance_enabled():
        return None
    return Response(
        {'error': f'{feature} is not available. It is a simulated '
                  f'(paper-trading) product with no real pricing or '
                  f'reserves behind it.',
         'code': 'mock_finance_disabled'},
        status=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


# APY is always a fraction (0.085 = 8.5%/yr) and is capped: no plan,
# legacy row, or client input can accrue above this (audit C3).
MAX_APY_FRACTION = Decimal('0.25')

# Earn plans, looked up server-side by asset (+ optional term). The
# client never supplies APY. Rates mirror the Earn page; they are
# paper yields, gated to mock finance like everything else here.
EARN_PLANS = {
    'USDT': {'apy': Decimal('0.12'), 'min': Decimal('10')},
    'BTC': {'apy': Decimal('0.05'), 'min': Decimal('0.001')},
    'ETH': {'apy': Decimal('0.045'), 'min': Decimal('0.01')},
    'SOL': {'apy': Decimal('0.085'), 'min': Decimal('0.1')},
}
# term_days -> APY boost (fraction). 0 = flexible, no maturity lock.
EARN_TERMS = {
    0: Decimal('0'),
    30: Decimal('0.015'),
    90: Decimal('0.03'),
    180: Decimal('0.05'),
}

# Invest pledge rates (fraction), server-side only.
PLEDGE_RATES = {
    'USDT': Decimal('0.18'),
    'BTC': Decimal('0.08'),
    'ETH': Decimal('0.06'),
}

# Quantify plans. dailyInterest is a percent per day as displayed;
# the stored APY fraction is capped at MAX_APY_FRACTION, so these
# advertised rates do NOT accrue as shown -- they must be re-priced
# to sane levels before any real (non-mock) launch (audit H6).
QUANTIFY_PLANS = [
    {'id': 1, 'title': 'USDT Arbitrage 1 day quantitative trading', 'days': 1, 'dailyInterest': 0.28, 'min': 10, 'max': 100, 'soldOut': 12},
    {'id': 2, 'title': 'USDT Arbitrage 2 days quantitative trading', 'days': 2, 'dailyInterest': 0.35, 'min': 100, 'max': 500, 'soldOut': 45},
    {'id': 3, 'title': 'USDT Arbitrage 30 days quantitative trading', 'days': 30, 'dailyInterest': 0.50, 'min': 500, 'max': 1000, 'soldOut': 78},
    {'id': 4, 'title': 'USDT Arbitrage 90 days quantitative trading', 'days': 90, 'dailyInterest': 0.80, 'min': 1000, 'max': 5000, 'soldOut': 89},
    {'id': 5, 'title': 'USDT Arbitrage 180 days quantitative trading', 'days': 180, 'dailyInterest': 1.20, 'min': 5000, 'max': 10000, 'soldOut': 95},
    {'id': 6, 'title': 'USDT Arbitrage 360 days quantitative trading', 'days': 360, 'dailyInterest': 2.00, 'min': 10000, 'max': 50000, 'soldOut': 98},
]

COPY_MASTERS = [
    {'name': 'Alpha Whale', 'roi': '+148.5%', 'win_rate': '82%', 'copiers': 1420, 'assets': ['BTC', 'ETH'], 'risk': 'Moderate'},
    {'name': 'Solana Sniper', 'roi': '+234.1%', 'win_rate': '76%', 'copiers': 980, 'assets': ['SOL', 'JUP'], 'risk': 'High'},
    {'name': 'Delta Neutral Bot', 'roi': '+45.2%', 'win_rate': '94%', 'copiers': 3100, 'assets': ['USDT', 'BTC'], 'risk': 'Low'},
]


def capped_apy(apy):
    """APY fraction clamped to [0, MAX_APY_FRACTION]."""
    apy = Decimal(str(apy))
    if apy.is_nan() or apy.is_infinite() or apy < 0:
        return Decimal('0')
    return min(apy, MAX_APY_FRACTION)


def accrued_yield(stake, now=None):
    """Yield accrued so far: principal x capped APY x elapsed years.

    Accrual stops at maturity. Quantized down to 8dp so redemption
    never credits more than accrued.
    """
    now = now or timezone.now()
    end = now
    if stake.maturity_at and stake.maturity_at < end:
        end = stake.maturity_at
    seconds = Decimal(str(max(0.0, (end - stake.created_at).total_seconds())))
    years = seconds / Decimal(str(365 * 24 * 3600))
    earned = Decimal(str(stake.amount)) * capped_apy(stake.apy) * years
    return earned.quantize(Decimal('0.00000001'), rounding=ROUND_DOWN)
