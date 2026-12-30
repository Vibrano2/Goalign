"""Live crypto options chain from public provider data.

OKX is primary (opt-summary carries IV and greeks; instruments,
tickers, mark-price and open-interest join on instId). Deribit is
the fallback (book summary by currency; greeks are not in that
payload, so they stay null rather than being invented).

Display only: Goaling does not trade or settle options. Prices are
normalized to USD per 1 unit of underlying. Provider bid/ask/last
are quoted in coin on both venues, so they are multiplied by the
provider underlying/forward price; OKX markPx is already USD.

Caching: Django cache (locmem by default, so per process on
cPanel; each worker refreshes at most once per TTL, still far
inside provider limits). Fresh TTL 45s. The last good payload is
kept for 15 minutes and served with stale=true if both providers
fail, so a provider outage degrades to labelled old data, then to
an honest 503, never to fabricated quotes.
"""
import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from django.core.cache import cache

logger = logging.getLogger(__name__)

UPSTREAM_TIMEOUT_SECONDS = 5
MAX_UPSTREAM_BYTES = 6_000_000
FRESH_TTL_SECONDS = 45
STALE_TTL_SECONDS = 900

# symbol -> (underlying, OKX uly, Deribit currency)
SUPPORTED = {
    'BTCUSDT': ('BTC', 'BTC-USD', 'BTC'),
    'ETHUSDT': ('ETH', 'ETH-USD', 'ETH'),
}

OKX_BASE = 'https://www.okx.com/api/v5'
DERIBIT_BASE = 'https://www.deribit.com/api/v2/public'


class OptionsChainUnavailable(Exception):
    pass


def _fetch_json(url):
    request = urllib.request.Request(url, headers={
        'Accept': 'application/json',
        'User-Agent': 'Goalign-Backend/1.0',
    })
    try:
        with urllib.request.urlopen(
                request, timeout=UPSTREAM_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_UPSTREAM_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning('Options provider fetch failed %s: %s', url, exc)
        return None
    if len(raw) > MAX_UPSTREAM_BYTES:
        logger.warning('Options provider response too large %s', url)
        return None
    try:
        payload = json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _num(value):
    try:
        if value in (None, ''):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _usd(coin_price, underlying_price):
    if coin_price is None or not underlying_price:
        return None
    return round(coin_price * underlying_price, 2)


def _iso_from_ms(ms):
    value = _num(ms)
    if not value:
        return None
    return datetime.fromtimestamp(
        value / 1000, tz=timezone.utc).isoformat()


def _group_rows(contracts):
    """contracts: list of dicts with expiry/strike/type -> chain rows
    grouped by (expiry, strike) with call/put sides, plus expiries."""
    grouped = {}
    for contract in contracts:
        key = (contract['expiry'], contract['strike'])
        row = grouped.setdefault(key, {
            'expiry': contract['expiry'],
            'strike': contract['strike'],
            'call': None,
            'put': None,
        })
        row[contract['type']] = {
            k: contract[k] for k in (
                'instrument', 'bid', 'ask', 'mark', 'last', 'iv',
                'delta', 'gamma', 'theta', 'vega',
                'open_interest', 'volume_24h')
        }
    chain = [grouped[key] for key in sorted(grouped)]
    expiries = sorted({row['expiry'] for row in chain})
    return chain, expiries


def fetch_okx_chain(underlying, uly):
    """Normalized chain dict from OKX, or None on any failure."""
    query = urllib.parse.urlencode({'uly': uly})
    summary = _fetch_json(f'{OKX_BASE}/public/opt-summary?{query}')
    if not summary or summary.get('code') != '0' or not summary.get('data'):
        return None
    instruments = _fetch_json(
        f'{OKX_BASE}/public/instruments?instType=OPTION&{query}')
    if not instruments or instruments.get('code') != '0':
        return None
    tickers = _fetch_json(
        f'{OKX_BASE}/market/tickers?instType=OPTION&{query}')
    marks = _fetch_json(
        f'{OKX_BASE}/public/mark-price?instType=OPTION&{query}')
    interest = _fetch_json(
        f'{OKX_BASE}/public/open-interest?instType=OPTION&{query}')

    inst_by_id = {row.get('instId'): row
                  for row in instruments.get('data') or []}
    ticker_by_id = {row.get('instId'): row for row in
                    (tickers or {}).get('data') or []}
    mark_by_id = {row.get('instId'): row for row in
                  (marks or {}).get('data') or []}
    oi_by_id = {row.get('instId'): row for row in
                (interest or {}).get('data') or []}

    # OKX lists two families per underlying: inverse coin-settled
    # (BTC-USD, quotes in coin) and linear USD-settled (BTC-USD_UM,
    # quotes in USD), often for the same expiry/strike. Prefer the
    # linear family so one row per strike carries USD quotes;
    # convert inverse quotes at the forward price when it is the
    # only family for that contract.
    by_contract = {}
    underlying_price = None
    for row in summary['data']:
        inst = inst_by_id.get(row.get('instId'))
        if not inst or inst.get('state') != 'live':
            continue
        strike = _num(inst.get('stk'))
        expiry = _iso_from_ms(inst.get('expTime'))
        if strike is None or not expiry:
            continue
        fwd = _num(row.get('fwdPx'))
        if fwd:
            underlying_price = fwd
        linear = inst.get('ctType') == 'linear'
        factor = 1.0 if linear else fwd

        def conv(value):
            number = _num(value)
            if number is None or not factor:
                return None
            return round(number * factor, 2)

        ticker = ticker_by_id.get(row['instId'], {})
        contract = {
            'instrument': row['instId'],
            'expiry': expiry,
            'strike': strike,
            'type': 'call' if inst.get('optType') == 'C' else 'put',
            'bid': conv(ticker.get('bidPx')),
            'ask': conv(ticker.get('askPx')),
            'mark': conv((mark_by_id.get(row['instId']) or {})
                         .get('markPx')),
            'last': conv(ticker.get('last')),
            'iv': _num(row.get('markVol')),
            'delta': _num(row.get('deltaBS') or row.get('delta')),
            'gamma': _num(row.get('gammaBS') or row.get('gamma')),
            'theta': conv(row.get('thetaBS') or row.get('theta')),
            'vega': conv(row.get('vegaBS') or row.get('vega')),
            'open_interest': _num((oi_by_id.get(row['instId']) or {})
                                  .get('oi')),
            'volume_24h': _num(ticker.get('vol24h')),
            '_linear': linear,
        }
        key = (expiry, strike, contract['type'])
        existing = by_contract.get(key)
        if existing is None or (linear and not existing['_linear']):
            by_contract[key] = contract
    contracts = list(by_contract.values())
    for contract in contracts:
        contract.pop('_linear', None)
    if not contracts:
        return None
    # Header/ATM price is spot, not an expiry forward (forwards
    # differ per expiry and would mislabel the ATM strike).
    spot = _fetch_json(
        f'{OKX_BASE}/market/ticker?instId={underlying}-USDT')
    spot_rows = (spot or {}).get('data') or []
    if spot_rows:
        underlying_price = _num(spot_rows[0].get('last')) \
            or underlying_price
    chain, expiries = _group_rows(contracts)
    return {
        'underlying': underlying,
        'markPrice': underlying_price,
        'source': 'okx',
        'expiries': expiries,
        'chain': chain,
    }


DERIBIT_INSTRUMENT_RE = re.compile(
    r'^(BTC|ETH)-(\d{1,2})([A-Z]{3})(\d{2})-(\d+(?:\.\d+)?)-([CP])$')
_MONTHS = {name: index + 1 for index, name in enumerate(
    ('JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN',
     'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'))}


def _deribit_expiry(day, month_name, year2):
    month = _MONTHS.get(month_name)
    if not month:
        return None
    # Deribit options expire 08:00 UTC.
    return datetime(2000 + int(year2), month, int(day), 8,
                    tzinfo=timezone.utc).isoformat()


def fetch_deribit_chain(underlying, currency):
    """Normalized chain dict from Deribit, or None on any failure.
    Greeks are not in the book summary: null, never invented.
    Open interest from Deribit is delayed (about 8 hours)."""
    query = urllib.parse.urlencode(
        {'currency': currency, 'kind': 'option'})
    payload = _fetch_json(
        f'{DERIBIT_BASE}/get_book_summary_by_currency?{query}')
    rows = (payload or {}).get('result')
    if not isinstance(rows, list) or not rows:
        return None
    contracts = []
    underlying_price = None
    for row in rows:
        match = DERIBIT_INSTRUMENT_RE.match(
            str(row.get('instrument_name') or ''))
        if not match:
            continue
        _, day, month_name, year2, strike, cp = match.groups()
        expiry = _deribit_expiry(day, month_name, year2)
        if not expiry:
            continue
        spot = _num(row.get('underlying_price'))
        if spot:
            underlying_price = spot
        mark_iv = _num(row.get('mark_iv'))
        contracts.append({
            'instrument': row['instrument_name'],
            'expiry': expiry,
            'strike': float(strike),
            'type': 'call' if cp == 'C' else 'put',
            'bid': _usd(_num(row.get('bid_price')), spot),
            'ask': _usd(_num(row.get('ask_price')), spot),
            'mark': _usd(_num(row.get('mark_price')), spot),
            'last': _usd(_num(row.get('last')), spot),
            'iv': round(mark_iv / 100, 6) if mark_iv is not None else None,
            'delta': None,
            'gamma': None,
            'theta': None,
            'vega': None,
            'open_interest': _num(row.get('open_interest')),
            'volume_24h': _num(row.get('volume')),
        })
    if not contracts:
        return None
    chain, expiries = _group_rows(contracts)
    return {
        'underlying': underlying,
        'markPrice': underlying_price,
        'source': 'deribit',
        'expiries': expiries,
        'chain': chain,
    }


def get_options_chain(symbol):
    """Cached chain for BTCUSDT/ETHUSDT.

    Returns payload dict with fetched_at/stale/age_seconds added.
    Raises OptionsChainUnavailable when no provider answers and no
    recent cached payload exists."""
    symbol = str(symbol or '').strip().upper()
    if symbol not in SUPPORTED:
        raise ValueError(f'Unsupported options symbol: {symbol}')
    underlying, uly, currency = SUPPORTED[symbol]
    fresh_key = f'options-chain:fresh:{symbol}'
    stale_key = f'options-chain:last-good:{symbol}'

    cached = cache.get(fresh_key)
    if cached is not None:
        return _with_age(cached, stale=False)

    payload = fetch_okx_chain(underlying, uly)
    if payload is None:
        payload = fetch_deribit_chain(underlying, currency)
    if payload is None:
        last_good = cache.get(stale_key)
        if last_good is not None:
            return _with_age(last_good, stale=True)
        raise OptionsChainUnavailable(
            'Options market data is unavailable right now. '
            'Please try again shortly.')

    payload = dict(payload)
    payload['symbol'] = symbol
    payload['_fetched_epoch'] = time.time()
    cache.set(fresh_key, payload, FRESH_TTL_SECONDS)
    cache.set(stale_key, payload, STALE_TTL_SECONDS)
    return _with_age(payload, stale=False)


def _with_age(payload, stale):
    result = {k: v for k, v in payload.items()
              if not k.startswith('_')}
    fetched = payload.get('_fetched_epoch') or time.time()
    result['fetched_at'] = datetime.fromtimestamp(
        fetched, tz=timezone.utc).isoformat()
    result['age_seconds'] = max(0, int(time.time() - fetched))
    result['stale'] = bool(stale)
    return result
