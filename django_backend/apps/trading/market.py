"""Public market-data proxy for chart history (page-test bug fix).

Trade/Futures used to fetch ``/bybit-api/v5/market/kline`` which only
existed as a Vite dev-server proxy; in production the static host
returned index.html and the pages crashed parsing it as JSON.

This endpoint proxies exactly one allowlisted Bybit public endpoint
(kline) with validated params, no credentials, a short cache and a
timeout, so production needs no special web-server rewrite. It is
authenticated (the chart pages are protected) and throttled, so it
cannot be used as an open proxy.
"""
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request

from django.core.cache import cache
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

logger = logging.getLogger(__name__)

BYBIT_KLINE_URL = 'https://api.bybit.com/v5/market/kline'
ALLOWED_CATEGORIES = {'spot', 'linear'}
ALLOWED_INTERVALS = {
    '1', '3', '5', '15', '30', '60', '120', '240', '360', '720',
    'D', 'W', 'M',
}
SYMBOL_RE = re.compile(r'^[A-Z0-9]{3,20}$')
CACHE_SECONDS = 10
UPSTREAM_TIMEOUT_SECONDS = 5
MAX_UPSTREAM_BYTES = 1_000_000


def fetch_bybit_kline(category, symbol, interval, limit):
    """Fetch klines from Bybit. Returns the parsed payload dict, or
    None on any upstream/network/parse failure. No credentials are
    sent; this is a public market-data endpoint."""
    query = urllib.parse.urlencode({
        'category': category,
        'symbol': symbol,
        'interval': interval,
        'limit': limit,
    })
    request = urllib.request.Request(
        f'{BYBIT_KLINE_URL}?{query}',
        headers={
            'Accept': 'application/json',
            'User-Agent': 'Goalign-Backend/1.0',
        },
    )
    try:
        with urllib.request.urlopen(
                request, timeout=UPSTREAM_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_UPSTREAM_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning('Bybit kline fetch failed: %s', exc)
        return None
    if len(raw) > MAX_UPSTREAM_BYTES:
        logger.warning('Bybit kline response too large')
        return None
    try:
        payload = json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        logger.warning('Bybit kline response was not JSON')
        return None
    if not isinstance(payload, dict):
        return None
    return payload


class MarketKlineView(APIView):
    """GET /api/market/kline?category=spot|linear&symbol=BTCUSDT
    &interval=1&limit=200 -- Bybit kline payload, proxied + cached."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'market_data'

    def get(self, request):
        category = str(request.query_params.get('category') or '').strip()
        symbol = str(request.query_params.get('symbol') or '').strip().upper()
        interval = str(request.query_params.get('interval') or '').strip()
        raw_limit = str(request.query_params.get('limit') or '200').strip()

        if category not in ALLOWED_CATEGORIES:
            return Response(
                {'error': 'category must be spot or linear'},
                status=status.HTTP_400_BAD_REQUEST)
        if not SYMBOL_RE.match(symbol):
            return Response(
                {'error': 'invalid symbol'},
                status=status.HTTP_400_BAD_REQUEST)
        if interval not in ALLOWED_INTERVALS:
            return Response(
                {'error': 'invalid interval'},
                status=status.HTTP_400_BAD_REQUEST)
        try:
            limit = int(raw_limit)
        except ValueError:
            limit = 0
        if not 1 <= limit <= 1000:
            return Response(
                {'error': 'limit must be between 1 and 1000'},
                status=status.HTTP_400_BAD_REQUEST)

        cache_key = f'market-kline:{category}:{symbol}:{interval}:{limit}'
        payload = cache.get(cache_key)
        if payload is None:
            payload = fetch_bybit_kline(category, symbol, interval, limit)
            if payload is None or payload.get('retCode') != 0:
                return Response(
                    {'error': 'Market data unavailable'},
                    status=status.HTTP_502_BAD_GATEWAY)
            cache.set(cache_key, payload, CACHE_SECONDS)
        return Response(payload)
