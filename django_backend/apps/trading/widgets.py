"""Public home-page market widgets: FX rates, Fear & Greed, global
crypto stats. Display only, real provider data or honest nulls/503,
never fabricated numbers.

Providers:
- FX: Frankfurter v2 (central-bank reference rates, no key).
  GET https://api.frankfurter.dev/v2/rates?base=USD&quotes=...
  Verified live shape: [{date, base, quote, rate}, ...].
- Fear & Greed: Alternative.me (no key).
  GET https://api.alternative.me/fng/?limit=1
  Verified live shape: {data: [{value, value_classification,
  timestamp}, ...]}. Attribution is required by the provider and
  is returned in every payload.
- Global market cap / dominance: CoinMarketCap Pro API, key from
  the CMC_API_KEY environment variable only. When the variable is
  absent or empty the provider is never called and the widget is
  reported unavailable (global=null, global_available=false) so
  the client hides it instead of showing invented figures.
  Attribution is required by CMC terms and is returned in every
  payload.

Decisions (documented for the client half):
- FX partial responses: NGN and EUR are required (the currencies
  the home page converts with); a response missing either, or with
  a non-positive/non-numeric rate for either, is a provider
  failure. Other quotes are included only when present with a
  valid positive rate and omitted otherwise, so one dropped quote
  cannot blank the whole widget.
- Widgets degrade independently: GET /api/market/widgets returns
  200 with per-widget nulls + *_available flags when at least one
  widget has data (fresh or stale-labelled). Only when both are
  unavailable does it return 503 code=widgets_unavailable.
- Timestamps (fetched_at, fear_greed.timestamp) are ISO 8601 UTC.

Caching: Django cache (locmem by default, per process on cPanel).
Fresh TTLs: FX 8h (reference rates update about daily), Fear &
Greed 1h, CMC global 1h. Last-good payloads are kept longer
(FX 7d, Fear & Greed 3d, CMC 3d) and served with stale=true and
age_seconds when the provider fails. A 60s failure cooldown stops
a provider outage turning every page view into an upstream call.
"""
import json
import logging
import math
import os
import time
from datetime import datetime, timezone
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.core.cache import cache
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

logger = logging.getLogger(__name__)

UPSTREAM_TIMEOUT_SECONDS = 5
MAX_UPSTREAM_BYTES = 512_000
FAILURE_COOLDOWN_SECONDS = 60

FX_QUOTES = ('NGN', 'EUR', 'GBP', 'GHS', 'KES', 'ZAR', 'AED')
FX_REQUIRED_QUOTES = ('NGN', 'EUR')
FX_URL = ('https://api.frankfurter.dev/v2/rates'
          '?base=USD&quotes=' + ','.join(FX_QUOTES))
FX_FRESH_TTL_SECONDS = 8 * 60 * 60
FX_LAST_GOOD_TTL_SECONDS = 7 * 24 * 60 * 60

FEAR_GREED_URL = 'https://api.alternative.me/fng/?limit=1'
FEAR_GREED_FRESH_TTL_SECONDS = 60 * 60
FEAR_GREED_LAST_GOOD_TTL_SECONDS = 3 * 24 * 60 * 60

CMC_GLOBAL_URL = ('https://pro-api.coinmarketcap.com'
                  '/v1/global-metrics/quotes/latest')
CMC_FRESH_TTL_SECONDS = 60 * 60
CMC_LAST_GOOD_TTL_SECONDS = 3 * 24 * 60 * 60


def _fetch_json(url, headers=None):
    """GET one allowlisted provider URL. Returns parsed JSON, or
    None on any network/HTTP/size/parse failure. The CMC key, when
    present, travels only in the X-CMC_PRO_API_KEY header and is
    never logged (only the URL, which carries no secret)."""
    request_headers = {
        'Accept': 'application/json',
        'User-Agent': 'Goalign-Backend/1.0',
    }
    if headers:
        request_headers.update(headers)
    request = Request(url, headers=request_headers)
    try:
        with urlopen(request,
                     timeout=UPSTREAM_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_UPSTREAM_BYTES + 1)
    except (URLError, TimeoutError, OSError) as exc:
        logger.warning('Market widget fetch failed %s: %s', url, exc)
        return None
    if len(raw) > MAX_UPSTREAM_BYTES:
        logger.warning('Market widget response too large %s', url)
        return None
    try:
        return json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        logger.warning('Market widget response was not JSON %s', url)
        return None


def _positive_number(value):
    """float(value) when it is a finite number > 0, else None.
    Booleans are rejected even though bool is an int subclass."""
    if isinstance(value, bool) or value in (None, ''):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return number


def _with_age(payload, stale):
    result = {k: v for k, v in payload.items()
              if not k.startswith('_')}
    fetched = payload.get('_fetched_epoch') or time.time()
    result['fetched_at'] = datetime.fromtimestamp(
        fetched, tz=timezone.utc).isoformat()
    result['stale'] = stale
    result['age_seconds'] = max(0, int(time.time() - fetched))
    return result


def _cached_or_fetch(name, fresh_ttl, last_good_ttl, fetch):
    """Fresh cache -> provider -> stale last-good -> None.

    Returns (payload_with_age, stale) or (None, False)."""
    fresh_key = f'market-widgets:{name}:fresh'
    last_good_key = f'market-widgets:{name}:last-good'
    failure_key = f'market-widgets:{name}:provider-failed'

    cached = cache.get(fresh_key)
    if cached is not None:
        return _with_age(cached, stale=False), False

    payload = None
    if cache.get(failure_key) is None:
        payload = fetch()
        if payload is None:
            cache.set(failure_key, True, FAILURE_COOLDOWN_SECONDS)
    if payload is None:
        last_good = cache.get(last_good_key)
        if last_good is not None:
            return _with_age(last_good, stale=True), True
        return None, False

    payload = dict(payload)
    payload['_fetched_epoch'] = time.time()
    cache.set(fresh_key, payload, fresh_ttl)
    cache.set(last_good_key, payload, last_good_ttl)
    return _with_age(payload, stale=False), False


# ------------------------------------------------------------------
# FX (Frankfurter)
# ------------------------------------------------------------------
def fetch_fx():
    """Normalized FX payload, or None on provider failure.

    NGN and EUR are required with valid positive rates; other
    quotes are kept only when valid (see module docstring)."""
    rows = _fetch_json(FX_URL)
    if not isinstance(rows, list) or not rows:
        return None
    rates = {}
    dates = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get('base') or '').upper() != 'USD':
            continue
        quote = str(row.get('quote') or '').upper()
        if quote not in FX_QUOTES or quote in rates:
            continue
        rate = _positive_number(row.get('rate'))
        if rate is None:
            continue
        try:
            date = datetime.strptime(
                str(row.get('date') or ''), '%Y-%m-%d').date()
        except ValueError:
            continue
        rates[quote] = rate
        dates.append(date)
    if any(quote not in rates for quote in FX_REQUIRED_QUOTES):
        logger.warning('Frankfurter response missing required '
                       'quotes; got %s', sorted(rates))
        return None
    return {
        'base': 'USD',
        # Stable quote order regardless of provider row order.
        'rates': {q: rates[q] for q in FX_QUOTES if q in rates},
        'date': max(dates).isoformat(),
        'source': 'Frankfurter (central bank reference rates)',
    }


def get_fx():
    """(payload, stale) or (None, False) when unavailable."""
    return _cached_or_fetch(
        'fx', FX_FRESH_TTL_SECONDS, FX_LAST_GOOD_TTL_SECONDS,
        fetch_fx)


# ------------------------------------------------------------------
# Fear & Greed (Alternative.me)
# ------------------------------------------------------------------
def fetch_fear_greed():
    payload = _fetch_json(FEAR_GREED_URL)
    if not isinstance(payload, dict):
        return None
    rows = payload.get('data')
    if not isinstance(rows, list) or not rows:
        return None
    row = rows[0]
    if not isinstance(row, dict):
        return None
    try:
        value = int(str(row.get('value')).strip())
        timestamp = int(str(row.get('timestamp')).strip())
    except (TypeError, ValueError):
        return None
    classification = str(row.get('value_classification') or '').strip()
    if not 0 <= value <= 100 or timestamp <= 0 or not classification:
        return None
    return {
        'value': value,
        'classification': classification,
        'timestamp': datetime.fromtimestamp(
            timestamp, tz=timezone.utc).isoformat(),
        'source': 'Alternative.me',
        'attribution': 'Fear & Greed Index by Alternative.me',
    }


def get_fear_greed():
    return _cached_or_fetch(
        'fear-greed', FEAR_GREED_FRESH_TTL_SECONDS,
        FEAR_GREED_LAST_GOOD_TTL_SECONDS, fetch_fear_greed)


# ------------------------------------------------------------------
# Global market stats (CoinMarketCap, key-gated)
# ------------------------------------------------------------------
def fetch_cmc_global(api_key):
    payload = _fetch_json(
        CMC_GLOBAL_URL, headers={'X-CMC_PRO_API_KEY': api_key})
    if not isinstance(payload, dict):
        return None
    status_block = payload.get('status')
    if isinstance(status_block, dict):
        error_code = status_block.get('error_code')
        if error_code not in (None, 0, '0'):
            logger.warning('CoinMarketCap global error_code=%s',
                           error_code)
            return None
    data = payload.get('data')
    if not isinstance(data, dict):
        return None
    quote = data.get('quote')
    usd = quote.get('USD') if isinstance(quote, dict) else None
    total_market_cap = _positive_number(
        usd.get('total_market_cap') if isinstance(usd, dict) else None)
    btc_dominance = _positive_number(data.get('btc_dominance'))
    eth_dominance = _positive_number(data.get('eth_dominance'))
    if (total_market_cap is None or btc_dominance is None
            or eth_dominance is None
            or btc_dominance > 100 or eth_dominance > 100):
        return None
    return {
        'total_market_cap_usd': total_market_cap,
        'btc_dominance': btc_dominance,
        'eth_dominance': eth_dominance,
        'source': 'CoinMarketCap',
        'attribution': 'Data provided by CoinMarketCap.com',
    }


def get_cmc_global():
    """(payload, stale), or (None, False) when no CMC_API_KEY is
    configured (provider never called) or data is unavailable."""
    api_key = os.getenv('CMC_API_KEY', '').strip()
    if not api_key:
        return None, False
    return _cached_or_fetch(
        'cmc-global', CMC_FRESH_TTL_SECONDS,
        CMC_LAST_GOOD_TTL_SECONDS,
        lambda: fetch_cmc_global(api_key))


# ------------------------------------------------------------------
# Views
# ------------------------------------------------------------------
class MarketFxView(APIView):
    """GET /api/market/fx -- USD reference rates for NGN, EUR, GBP,
    GHS, KES, ZAR, AED (NGN+EUR guaranteed, others when valid)."""

    permission_classes = [AllowAny]  # public, read-only market data
    authentication_classes = []  # an expired JWT must not break home
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'market_data'

    def get(self, request):
        payload, _stale = get_fx()
        if payload is None:
            return Response(
                {'success': False,
                 'code': 'fx_unavailable',
                 'message': 'Exchange rates are unavailable right '
                            'now. Please try again shortly.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(payload, status=status.HTTP_200_OK)


class MarketWidgetsView(APIView):
    """GET /api/market/widgets -- Fear & Greed + CMC global stats.

    200 with per-widget nulls/flags when at least one widget has
    data; 503 code=widgets_unavailable only when both are down
    (or CMC is unconfigured and Fear & Greed is down)."""

    permission_classes = [AllowAny]  # public, read-only market data
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'market_data'

    def get(self, request):
        fear_greed, _ = get_fear_greed()
        global_stats, _ = get_cmc_global()
        body = {
            'fear_greed': fear_greed,
            'fear_greed_available': fear_greed is not None,
            'global': global_stats,
            'global_available': global_stats is not None,
        }
        if fear_greed is None and global_stats is None:
            body.update({
                'success': False,
                'code': 'widgets_unavailable',
                'message': 'Market widgets are unavailable right '
                           'now. Please try again shortly.',
            })
            return Response(
                body, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(body, status=status.HTTP_200_OK)
