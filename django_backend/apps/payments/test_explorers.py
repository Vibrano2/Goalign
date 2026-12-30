"""Named explorer clients: Routescan ETH, NodeReal BNB, TronGrid,
mempool BTC. Fail-closed without keys; all provider calls mocked."""
import os
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.payments import verification
from apps.payments.verification import (
    auto_detect_supported, explorer_status, scan_address_txs,
    verify_deposit_tx)

USER = '0x' + '11' * 20
OTHER = '0x' + '33' * 20
TX1 = '0x' + 'a' * 64
TX2 = '0x' + 'b' * 64
TX3 = '0x' + 'c' * 64
NO_GATE = {'DEPOSIT_EXPLORER_MIN_INTERVAL_SECONDS': '0'}


def clean_env(**extra):
    env = dict(NO_GATE)
    env.update(extra)
    return patch.dict(os.environ, env)


class ExplorerConfigTests(SimpleTestCase):
    def test_eth_bnb_disabled_without_keys(self):
        with clean_env():
            for name in ('DEPOSIT_ROUTESCAN_API_KEY',
                         'DEPOSIT_NODEREAL_API_KEY',
                         'DEPOSIT_EXPLORER_API_URL_ERC20',
                         'DEPOSIT_EXPLORER_API_URL_BEP20'):
                os.environ.pop(name, None)
            self.assertFalse(auto_detect_supported('ETH', 'ERC20'))
            self.assertFalse(auto_detect_supported('BNB', 'BEP20'))
            self.assertTrue(auto_detect_supported('BTC', 'BTC'))
            self.assertTrue(auto_detect_supported('TRX', 'TRC20'))
            for asset, network in (('ETH', 'ERC20'), ('BNB', 'BEP20')):
                result = scan_address_txs(asset, network, USER)
                self.assertEqual(result.outcome, 'unsupported')
                self.assertIn('not configured', result.reason)
            status = {row['provider']: row
                      for row in explorer_status()}
            self.assertFalse(status['Routescan']['enabled'])
            self.assertFalse(status['NodeReal / BSCTrace']['enabled'])
            self.assertTrue(status['mempool.space']['enabled'])
            self.assertTrue(status['TronGrid']['enabled'])
            self.assertFalse(status['TronGrid']['configured'])

    def test_status_never_leaks_keys(self):
        with clean_env(DEPOSIT_ROUTESCAN_API_KEY='secret-routescan',
                       DEPOSIT_NODEREAL_API_KEY='secret-nodereal',
                       DEPOSIT_TRONGRID_API_KEY='secret-tron'):
            rendered = repr(explorer_status())
            self.assertNotIn('secret-', rendered)
            self.assertTrue(auto_detect_supported('ETH', 'ERC20'))
            self.assertTrue(auto_detect_supported('BNB', 'BEP20'))


class RoutescanScanTests(SimpleTestCase):
    def test_txlist_and_internal_merged_failed_filtered(self):
        seen = []

        def fake(url, payload=None, headers=None):
            seen.append((url, headers))
            self.assertNotIn('test-key', url)  # header only
            self.assertEqual(headers.get('apikey'), 'test-key')
            if 'action=txlistinternal' in url:
                return {'status': '1', 'message': 'OK', 'result': [
                    {'hash': TX2, 'to': USER, 'from': OTHER,
                     'value': '500000000000000000', 'isError': '0'},
                    {'hash': TX3, 'to': USER, 'from': OTHER,
                     'value': '1', 'isError': '1'},
                ]}
            return {'status': '1', 'message': 'OK', 'result': [
                {'hash': TX1, 'to': USER, 'from': OTHER,
                 'value': '1000000000000000000', 'isError': '0',
                 'txreceipt_status': '1'},
                {'hash': TX3, 'to': OTHER, 'from': USER,
                 'value': '1000', 'isError': '0'},
            ]}

        with clean_env(DEPOSIT_ROUTESCAN_API_KEY='test-key'):
            with patch.object(verification, '_http_json',
                              side_effect=fake):
                result = scan_address_txs('ETH', 'ERC20', USER)
        self.assertEqual(result.outcome, 'ok')
        self.assertEqual(result.txids, [TX1, TX2])
        self.assertEqual(len(seen), 2)

    def test_no_transactions_and_rate_limit_are_safe(self):
        with clean_env(DEPOSIT_ROUTESCAN_API_KEY='test-key'):
            with patch.object(
                    verification, '_http_json',
                    return_value={'status': '0',
                                  'message': 'No transactions found',
                                  'result': []}):
                result = scan_address_txs('ETH', 'ERC20', USER)
            self.assertEqual((result.outcome, result.txids),
                             ('ok', []))

            def limited(url, payload=None, headers=None):
                raise verification._Transient('HTTP 429 rate limited')
            with patch.object(verification, '_http_json',
                              side_effect=limited):
                result = scan_address_txs('ETH', 'ERC20', USER)
            self.assertEqual(result.outcome, 'transient')
            self.assertEqual(result.txids, [])


class NodeRealScanTests(SimpleTestCase):
    def test_external_internal_filtered(self):
        def fake(url, payload=None, headers=None):
            self.assertTrue(url.endswith('/test-key'))
            self.assertEqual(payload['method'], 'nr_getAssetTransfers')
            params = payload['params'][0]
            self.assertEqual(params['category'],
                             ['external', 'internal'])
            self.assertEqual(params['toAddress'], USER)
            self.assertEqual(params['toBlock'], 'latest')
            return {'result': {'transfers': [
                {'hash': TX1, 'to': USER, 'from': OTHER,
                 'value': hex(10 ** 18), 'asset': 'BNB',
                 'category': 'external', 'receiptsStatus': 1},
                {'hash': TX2, 'to': USER, 'from': OTHER,
                 'value': hex(5 * 10 ** 17), 'asset': 'BNB',
                 'category': 'internal', 'receiptsStatus': 1},
                {'hash': TX3, 'to': USER, 'from': OTHER,
                 'value': hex(10 ** 18), 'asset': 'BNB',
                 'category': 'external', 'receiptsStatus': 0},
            ]}}

        with clean_env(DEPOSIT_NODEREAL_API_KEY='test-key'):
            with patch.object(verification, '_http_json',
                              side_effect=fake):
                result = scan_address_txs('BNB', 'BEP20', USER)
        self.assertEqual(result.txids, [TX1, TX2])


class InternalNativeVerifyTests(SimpleTestCase):
    def _rpc_fake(self, to, value='0x0', status='0x1'):
        def fake(url, payload=None, headers=None):
            method = payload['method']
            if method == 'eth_getTransactionByHash':
                return {'result': {
                    'from': OTHER, 'to': to, 'value': value,
                    'blockNumber': hex(100)}}
            if method == 'eth_getTransactionReceipt':
                return {'result': {'status': status, 'logs': []}}
            if method == 'eth_blockNumber':
                return {'result': hex(102)}  # 3 confirmations
            raise AssertionError(method)
        return fake

    def test_eth_internal_transfer_credits_onchain_amount(self):
        contract = '0x' + '44' * 20

        def routescan(url, payload=None, headers=None):
            self.assertIn('action=txlistinternal', url)
            return {'status': '1', 'result': [
                {'hash': TX1, 'to': USER, 'from': contract,
                 'value': '250000000000000000', 'isError': '0'}]}

        def dispatch(url, payload=None, headers=None):
            if 'routescan' in url:
                return routescan(url, payload, headers)
            return self._rpc_fake(contract)(url, payload, headers)

        with clean_env(DEPOSIT_ROUTESCAN_API_KEY='test-key'):
            with patch.object(verification, '_http_json',
                              side_effect=dispatch):
                result = verify_deposit_tx('ETH', 'ERC20', TX1, USER)
        self.assertEqual(result.outcome, 'verified')
        self.assertEqual(result.amount, Decimal('0.25'))
        self.assertEqual(result.confirmations, 3)
        self.assertTrue(result.ready_to_credit)

    def test_bnb_internal_without_key_still_fails_closed(self):
        contract = '0x' + '44' * 20
        with clean_env():
            os.environ.pop('DEPOSIT_NODEREAL_API_KEY', None)
            with patch.object(verification, '_http_json',
                              side_effect=self._rpc_fake(contract)):
                result = verify_deposit_tx('BNB', 'BEP20', TX1, USER)
        self.assertEqual(result.outcome, 'failed')

    def test_reverted_tx_never_credits(self):
        with clean_env(DEPOSIT_ROUTESCAN_API_KEY='test-key'):
            with patch.object(
                    verification, '_http_json',
                    side_effect=self._rpc_fake(
                        USER, value=hex(10 ** 18), status='0x0')):
                result = verify_deposit_tx('ETH', 'ERC20', TX1, USER)
        self.assertEqual(result.outcome, 'failed')
        self.assertFalse(result.ready_to_credit)


class TronGridScanTests(SimpleTestCase):
    def test_confirmed_only_to_and_key_header(self):
        from apps.payments.hd import base58check_encode
        user = base58check_encode(b'\x41' + bytes(range(1, 21)))
        seen = []

        def fake(url, payload=None, headers=None):
            seen.append((url, headers))
            return {'data': [{
                'txID': 'd' * 64,
                'raw_data': {'contract': [{
                    'type': 'TransferContract',
                    'parameter': {'value': {
                        'owner_address': '41' + '22' * 20,
                        'to_address': verification
                        ._tron_hex_address(user),
                        'amount': 1000000}}}]}}]}

        with clean_env(DEPOSIT_TRONGRID_API_KEY='tron-key'):
            with patch.object(verification, '_http_json',
                              side_effect=fake):
                result = scan_address_txs('TRX', 'TRC20', user)
        self.assertEqual(result.txids, ['d' * 64])
        self.assertIn('only_confirmed=true', seen[0][0])
        self.assertIn('only_to=true', seen[0][0])
        self.assertEqual(seen[0][1].get('TRON-PRO-API-KEY'),
                         'tron-key')
