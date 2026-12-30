"""Options chain: provider normalization, fallback, cache, stale.

Fixtures mirror recorded live response shapes (OKX opt-summary /
instruments / tickers / mark-price / open-interest, Deribit book
summary). No test touches the network.
"""
import time
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from . import options_chain as oc

EXP_MS = '1798704000000'  # 2026-12-31T08:00:00Z-ish


def okx_payloads():
    return {
        'opt-summary': {'code': '0', 'data': [
            {'instId': 'BTC-USD-261231-50000-C', 'markVol': '0.55',
             'delta': '0.52', 'gamma': '0.00002', 'theta': '-40.5',
             'vega': '12.3', 'fwdPx': '50000'},
            {'instId': 'BTC-USD-261231-50000-P', 'markVol': '0.57',
             'delta': '-0.48', 'gamma': '0.00002', 'theta': '-38.1',
             'vega': '12.1', 'fwdPx': '50000'},
            {'instId': 'BTC-USD-261231-60000-C', 'markVol': '',
             'delta': '', 'gamma': '', 'theta': '', 'vega': '',
             'fwdPx': '50000'},
        ]},
        'instruments': {'code': '0', 'data': [
            {'instId': 'BTC-USD-261231-50000-C', 'stk': '50000',
             'optType': 'C', 'expTime': EXP_MS, 'state': 'live',
             'ctType': 'inverse'},
            {'instId': 'BTC-USD-261231-50000-P', 'stk': '50000',
             'optType': 'P', 'expTime': EXP_MS, 'state': 'live',
             'ctType': 'inverse'},
            {'instId': 'BTC-USD-261231-60000-C', 'stk': '60000',
             'optType': 'C', 'expTime': EXP_MS, 'state': 'live',
             'ctType': 'inverse'},
        ]},
        'tickers': {'code': '0', 'data': [
            {'instId': 'BTC-USD-261231-50000-C', 'bidPx': '0.04',
             'askPx': '0.042', 'last': '0.041', 'vol24h': '120'},
            {'instId': 'BTC-USD-261231-50000-P', 'bidPx': '0.038',
             'askPx': '0.04', 'last': '0.039', 'vol24h': '90'},
        ]},
        'mark-price': {'code': '0', 'data': [
            {'instId': 'BTC-USD-261231-50000-C', 'markPx': '0.04101'},
            {'instId': 'BTC-USD-261231-50000-P', 'markPx': '0.039005'},
        ]},
        'open-interest': {'code': '0', 'data': [
            {'instId': 'BTC-USD-261231-50000-C', 'oi': '321'},
            {'instId': 'BTC-USD-261231-50000-P', 'oi': '210'},
        ]},
    }


def deribit_payload():
    return {'result': [
        {'instrument_name': 'BTC-31DEC26-50000-C', 'bid_price': 0.04,
         'ask_price': 0.042, 'mark_price': 0.041, 'last': 0.0405,
         'mark_iv': 55.0, 'open_interest': 500.0, 'volume': 77.0,
         'underlying_price': 50000.0},
        {'instrument_name': 'BTC-31DEC26-50000-P', 'bid_price': 0.038,
         'ask_price': 0.04, 'mark_price': 0.039, 'last': None,
         'mark_iv': 57.5, 'open_interest': 410.0, 'volume': 60.0,
         'underlying_price': 50000.0},
        {'instrument_name': 'BTC-PERPETUAL', 'underlying_price': 50000.0},
    ]}


def fake_fetch(mapping):
    def _fetch(url):
        for key, payload in mapping.items():
            if key in url:
                return payload
        return None
    return _fetch


class OptionsChainServiceTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_okx_normalization_usd_and_greeks(self):
        with mock.patch.object(oc, '_fetch_json',
                               side_effect=fake_fetch(okx_payloads())):
            payload = oc.get_options_chain('BTCUSDT')
        self.assertEqual(payload['source'], 'okx')
        self.assertEqual(payload['markPrice'], 50000.0)
        self.assertFalse(payload['stale'])
        self.assertEqual(len(payload['expiries']), 1)
        row = next(r for r in payload['chain'] if r['strike'] == 50000)
        # Coin-quoted bid/ask converted at forward price.
        self.assertEqual(row['call']['bid'], 2000.0)
        self.assertEqual(row['call']['ask'], 2100.0)
        self.assertEqual(row['call']['mark'], 2050.5)
        self.assertEqual(row['call']['iv'], 0.55)
        self.assertEqual(row['call']['delta'], 0.52)
        self.assertEqual(row['call']['open_interest'], 321.0)
        self.assertEqual(row['put']['delta'], -0.48)
        # Missing provider values stay null, never invented.
        row60 = next(r for r in payload['chain'] if r['strike'] == 60000)
        self.assertIsNone(row60['call']['iv'])
        self.assertIsNone(row60['call']['bid'])
        self.assertIsNone(row60['put'])

    def test_okx_linear_family_preferred_usd_quotes(self):
        payloads = okx_payloads()
        payloads['opt-summary']['data'].append(
            {'instId': 'BTC-USD_UM-261231-50000-C', 'markVol': '0.56',
             'deltaBS': '0.51', 'gammaBS': '0.00002',
             'thetaBS': '-41.0', 'vegaBS': '12.0', 'fwdPx': '50000'})
        payloads['instruments']['data'].append(
            {'instId': 'BTC-USD_UM-261231-50000-C', 'stk': '50000',
             'optType': 'C', 'expTime': EXP_MS, 'state': 'live',
             'ctType': 'linear'})
        payloads['tickers']['data'].append(
            {'instId': 'BTC-USD_UM-261231-50000-C', 'bidPx': '2010',
             'askPx': '2110', 'last': '2060', 'vol24h': '55'})
        payloads['mark-price']['data'].append(
            {'instId': 'BTC-USD_UM-261231-50000-C',
             'markPx': '2055.0'})
        with mock.patch.object(oc, '_fetch_json',
                               side_effect=fake_fetch(payloads)):
            payload = oc.get_options_chain('BTCUSDT')
        row = next(r for r in payload['chain'] if r['strike'] == 50000)
        # Linear USD quotes win over inverse coin quotes, unconverted.
        self.assertEqual(row['call']['instrument'],
                         'BTC-USD_UM-261231-50000-C')
        self.assertEqual(row['call']['bid'], 2010.0)
        self.assertEqual(row['call']['mark'], 2055.0)
        self.assertEqual(row['call']['theta'], -41.0)

    def test_deribit_fallback_when_okx_down(self):
        mapping = {'deribit': deribit_payload()}
        with mock.patch.object(oc, '_fetch_json',
                               side_effect=fake_fetch(mapping)):
            payload = oc.get_options_chain('BTCUSDT')
        self.assertEqual(payload['source'], 'deribit')
        row = payload['chain'][0]
        self.assertEqual(row['strike'], 50000.0)
        self.assertEqual(row['expiry'], '2026-12-31T08:00:00+00:00')
        self.assertEqual(row['call']['mark'], 2050.0)
        self.assertEqual(row['call']['iv'], 0.55)
        self.assertIsNone(row['call']['delta'])  # not in summary
        self.assertEqual(row['put']['open_interest'], 410.0)

    def test_cache_hit_makes_no_second_provider_call(self):
        fetch = mock.Mock(side_effect=fake_fetch(okx_payloads()))
        with mock.patch.object(oc, '_fetch_json', fetch):
            oc.get_options_chain('BTCUSDT')
            first_calls = fetch.call_count
            oc.get_options_chain('BTCUSDT')
        self.assertGreater(first_calls, 0)
        self.assertEqual(fetch.call_count, first_calls)

    def test_stale_served_when_providers_fail_after_success(self):
        with mock.patch.object(oc, '_fetch_json',
                               side_effect=fake_fetch(okx_payloads())):
            oc.get_options_chain('BTCUSDT')
        cache.delete('options-chain:fresh:BTCUSDT')
        with mock.patch.object(oc, '_fetch_json', return_value=None):
            payload = oc.get_options_chain('BTCUSDT')
        self.assertTrue(payload['stale'])
        self.assertEqual(payload['source'], 'okx')
        self.assertIn('age_seconds', payload)

    def test_unavailable_raises_without_cache(self):
        with mock.patch.object(oc, '_fetch_json', return_value=None):
            with self.assertRaises(oc.OptionsChainUnavailable):
                oc.get_options_chain('ETHUSDT')

    def test_unsupported_symbol_rejected(self):
        with self.assertRaises(ValueError):
            oc.get_options_chain('SOLUSDT')


class OptionsChainEndpointTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_chain_endpoint_public_200(self):
        with mock.patch.object(oc, '_fetch_json',
                               side_effect=fake_fetch(okx_payloads())):
            response = self.client.get('/api/options/chain/BTCUSDT')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['symbol'], 'BTCUSDT')
        self.assertEqual(response.data['source'], 'okx')
        self.assertIn('fetched_at', response.data)

    def test_chain_endpoint_503_honest_when_providers_down(self):
        with mock.patch.object(oc, '_fetch_json', return_value=None):
            response = self.client.get('/api/options/chain/BTCUSDT')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['code'],
                         'options_chain_unavailable')

    def test_chain_endpoint_400_unknown_symbol(self):
        response = self.client.get('/api/options/chain/SOLUSDT')
        self.assertEqual(response.status_code, 400)

    def test_options_trade_still_gated(self):
        # Display-only chain must not unlock simulated-premium trading.
        response = self.client.post('/api/options/trade', {
            'symbol': 'BTCUSDT', 'type': 'call',
            'strike_price': '50000', 'size': '1'}, format='json')
        self.assertIn(response.status_code, (401, 403, 503))
