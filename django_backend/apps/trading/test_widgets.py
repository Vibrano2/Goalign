"""Market widgets: FX (Frankfurter), Fear & Greed (Alternative.me),
global stats (CoinMarketCap, key-gated).

Fixtures mirror the verified live response shapes. No test touches
the network: widgets.urlopen is mocked and routed by URL.
"""
import io
import json
import os
from unittest import mock
from urllib.error import URLError

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from . import widgets


def fx_rows():
    return [
        {'date': '2026-12-30', 'base': 'USD', 'quote': 'NGN',
         'rate': 1392.59},
        {'date': '2026-12-30', 'base': 'USD', 'quote': 'EUR',
         'rate': 0.85},
        {'date': '2026-12-30', 'base': 'USD', 'quote': 'GBP',
         'rate': 0.74},
        {'date': '2026-12-30', 'base': 'USD', 'quote': 'GHS',
         'rate': 12.1},
        {'date': '2026-12-30', 'base': 'USD', 'quote': 'KES',
         'rate': 129.0},
        {'date': '2026-12-30', 'base': 'USD', 'quote': 'ZAR',
         'rate': 16.7},
        {'date': '2026-12-30', 'base': 'USD', 'quote': 'AED',
         'rate': 3.67},
    ]


def fear_greed_payload():
    return {
        'name': 'Fear and Greed Index',
        'data': [{
            'value': '10',
            'value_classification': 'Extreme Fear',
            'timestamp': '1700000000',
            'time_until_update': '3600',
        }],
        'metadata': {'error': None},
    }


def cmc_payload():
    return {
        'status': {'error_code': 0, 'error_message': None},
        'data': {
            'btc_dominance': 57.12,
            'eth_dominance': 12.34,
            'quote': {'USD': {'total_market_cap': 3_210_000_000_000.5}},
        },
    }


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def fake_urlopen(mapping, calls):
    """mapping: URL substring -> payload (JSON-serialized), bytes,
    or an exception instance to raise."""
    def _urlopen(request, timeout=None):
        calls.append(request)
        for key, payload in mapping.items():
            if key in request.full_url:
                if isinstance(payload, Exception):
                    raise payload
                raw = (payload if isinstance(payload, bytes)
                       else json.dumps(payload).encode('utf-8'))
                return FakeResponse(raw)
        raise AssertionError(f'Unexpected URL {request.full_url}')
    return _urlopen


class WidgetsTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        env_patcher = mock.patch.dict(os.environ)
        env_patcher.start()
        self.addCleanup(env_patcher.stop)
        os.environ.pop('CMC_API_KEY', None)
        self.calls = []

    def mock_providers(self, mapping):
        return mock.patch.object(
            widgets, 'urlopen',
            side_effect=fake_urlopen(mapping, self.calls))

    def called_urls(self):
        return [request.full_url for request in self.calls]


class FxEndpointTests(WidgetsTestCase):
    def test_fx_parse_public_200(self):
        with self.mock_providers({'frankfurter': fx_rows()}):
            response = self.client.get('/api/market/fx')
        self.assertEqual(response.status_code, 200)
        data = response.data
        self.assertEqual(data['base'], 'USD')
        self.assertEqual(data['rates']['NGN'], 1392.59)
        self.assertEqual(data['rates']['EUR'], 0.85)
        self.assertEqual(
            list(data['rates']),
            ['NGN', 'EUR', 'GBP', 'GHS', 'KES', 'ZAR', 'AED'])
        self.assertEqual(data['date'], '2026-12-30')
        self.assertEqual(
            data['source'],
            'Frankfurter (central bank reference rates)')
        self.assertFalse(data['stale'])
        self.assertIn('fetched_at', data)
        self.assertIn('age_seconds', data)
        self.assertIn('base=USD', self.called_urls()[0])
        self.assertIn('quotes=NGN,EUR,GBP,GHS,KES,ZAR,AED',
                      self.called_urls()[0])

    def test_fx_cache_hit_makes_no_second_provider_call(self):
        with self.mock_providers({'frankfurter': fx_rows()}):
            first = self.client.get('/api/market/fx')
            second = self.client.get('/api/market/fx/')
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(self.calls), 1)

    def test_fx_partial_missing_optional_quote_still_serves(self):
        rows = [r for r in fx_rows() if r['quote'] != 'AED']
        with self.mock_providers({'frankfurter': rows}):
            response = self.client.get('/api/market/fx')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('AED', response.data['rates'])
        self.assertIn('NGN', response.data['rates'])

    def test_fx_missing_required_quote_is_503(self):
        rows = [r for r in fx_rows() if r['quote'] != 'NGN']
        with self.mock_providers({'frankfurter': rows}):
            response = self.client.get('/api/market/fx')
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.data['success'])
        self.assertEqual(response.data['code'], 'fx_unavailable')

    def test_fx_invalid_required_rate_is_503(self):
        rows = fx_rows()
        rows[1]['rate'] = -0.85  # EUR must be a positive number
        with self.mock_providers({'frankfurter': rows}):
            response = self.client.get('/api/market/fx')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['code'], 'fx_unavailable')

    def test_fx_stale_served_when_provider_fails_after_success(self):
        with self.mock_providers({'frankfurter': fx_rows()}):
            self.assertEqual(
                self.client.get('/api/market/fx').status_code, 200)
        cache.delete('market-widgets:fx:fresh')
        with self.mock_providers(
                {'frankfurter': URLError('provider down')}):
            response = self.client.get('/api/market/fx')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['stale'])
        self.assertEqual(response.data['rates']['NGN'], 1392.59)
        self.assertIn('age_seconds', response.data)

    def test_fx_503_without_cache_and_failure_cooldown(self):
        with self.mock_providers(
                {'frankfurter': URLError('provider down')}):
            first = self.client.get('/api/market/fx')
            second = self.client.get('/api/market/fx')
        self.assertEqual(first.status_code, 503)
        self.assertEqual(first.data['code'], 'fx_unavailable')
        self.assertIn('message', first.data)
        self.assertEqual(second.status_code, 503)
        # Cooldown: the second request must not hammer the provider.
        self.assertEqual(len(self.calls), 1)

    def test_fx_non_json_response_is_503(self):
        with self.mock_providers({'frankfurter': b'<html>nope</html>'}):
            response = self.client.get('/api/market/fx')
        self.assertEqual(response.status_code, 503)


class WidgetsEndpointTests(WidgetsTestCase):
    def test_fear_greed_parse_attribution_and_cmc_absent(self):
        with self.mock_providers(
                {'alternative.me': fear_greed_payload()}):
            response = self.client.get('/api/market/widgets')
        self.assertEqual(response.status_code, 200)
        fear = response.data['fear_greed']
        self.assertEqual(fear['value'], 10)
        self.assertEqual(fear['classification'], 'Extreme Fear')
        self.assertEqual(fear['timestamp'],
                         '2023-11-14T22:13:20+00:00')
        self.assertEqual(fear['source'], 'Alternative.me')
        self.assertEqual(fear['attribution'],
                         'Fear & Greed Index by Alternative.me')
        self.assertFalse(fear['stale'])
        self.assertIn('fetched_at', fear)
        self.assertIn('age_seconds', fear)
        self.assertTrue(response.data['fear_greed_available'])
        # No CMC_API_KEY: widget hidden, provider never called.
        self.assertIsNone(response.data['global'])
        self.assertFalse(response.data['global_available'])
        self.assertFalse(any('coinmarketcap' in url
                             for url in self.called_urls()))

    def test_cmc_present_parse_and_key_header(self):
        os.environ['CMC_API_KEY'] = 'test-key-not-real'
        with self.mock_providers({
                'alternative.me': fear_greed_payload(),
                'coinmarketcap': cmc_payload()}):
            response = self.client.get('/api/market/widgets')
        self.assertEqual(response.status_code, 200)
        global_stats = response.data['global']
        self.assertEqual(global_stats['total_market_cap_usd'],
                         3_210_000_000_000.5)
        self.assertEqual(global_stats['btc_dominance'], 57.12)
        self.assertEqual(global_stats['eth_dominance'], 12.34)
        self.assertEqual(global_stats['source'], 'CoinMarketCap')
        self.assertEqual(global_stats['attribution'],
                         'Data provided by CoinMarketCap.com')
        self.assertFalse(global_stats['stale'])
        self.assertTrue(response.data['global_available'])
        cmc_call = next(r for r in self.calls
                        if 'coinmarketcap' in r.full_url)
        headers = {k.lower(): v for k, v in cmc_call.headers.items()}
        self.assertEqual(headers['x-cmc_pro_api_key'],
                         'test-key-not-real')
        self.assertNotIn('test-key-not-real', cmc_call.full_url)

    def test_cmc_failure_degrades_to_200_with_global_null(self):
        os.environ['CMC_API_KEY'] = 'test-key-not-real'
        with self.mock_providers({
                'alternative.me': fear_greed_payload(),
                'coinmarketcap': URLError('provider down')}):
            response = self.client.get('/api/market/widgets')
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.data['fear_greed'])
        self.assertIsNone(response.data['global'])
        self.assertFalse(response.data['global_available'])

    def test_both_unavailable_is_503_widgets_unavailable(self):
        # Fear & Greed down and CMC unconfigured: nothing to show.
        with self.mock_providers(
                {'alternative.me': URLError('provider down')}):
            response = self.client.get('/api/market/widgets')
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.data['success'])
        self.assertEqual(response.data['code'], 'widgets_unavailable')
        self.assertIsNone(response.data['fear_greed'])
        self.assertIsNone(response.data['global'])
        self.assertFalse(response.data['global_available'])
        self.assertFalse(response.data['fear_greed_available'])

    def test_provider_failure_serves_stale_labelled_widgets(self):
        os.environ['CMC_API_KEY'] = 'test-key-not-real'
        with self.mock_providers({
                'alternative.me': fear_greed_payload(),
                'coinmarketcap': cmc_payload()}):
            self.assertEqual(
                self.client.get('/api/market/widgets').status_code,
                200)
        cache.delete('market-widgets:fear-greed:fresh')
        cache.delete('market-widgets:cmc-global:fresh')
        with self.mock_providers({
                'alternative.me': URLError('provider down'),
                'coinmarketcap': URLError('provider down')}):
            response = self.client.get('/api/market/widgets')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['fear_greed']['stale'])
        self.assertEqual(response.data['fear_greed']['value'], 10)
        self.assertTrue(response.data['global']['stale'])
        self.assertEqual(response.data['global']['btc_dominance'],
                         57.12)
        self.assertTrue(response.data['global_available'])

    def test_widgets_cache_hit_makes_no_second_provider_calls(self):
        os.environ['CMC_API_KEY'] = 'test-key-not-real'
        with self.mock_providers({
                'alternative.me': fear_greed_payload(),
                'coinmarketcap': cmc_payload()}):
            self.client.get('/api/market/widgets')
            first_calls = len(self.calls)
            self.client.get('/api/market/widgets/')
        self.assertEqual(first_calls, 2)
        self.assertEqual(len(self.calls), first_calls)

    def test_invalid_fear_greed_value_is_unavailable(self):
        payload = fear_greed_payload()
        payload['data'][0]['value'] = '250'  # outside 0-100
        with self.mock_providers({'alternative.me': payload}):
            response = self.client.get('/api/market/widgets')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['code'], 'widgets_unavailable')
