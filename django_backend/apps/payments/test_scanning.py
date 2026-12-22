"""Auto-detection tests: deposits found by scanning the assigned
address, no txid typed by the user. All chain APIs mocked."""
import os
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from apps.authentication.models import GoalignAccount
from apps.payments import manual_deposits, verification
from apps.payments.hd import base58check_encode
from apps.payments.manual_deposits import (
    create_manual_deposit, scan_deposit_addresses,
    verify_and_maybe_credit)
from apps.payments.models import ManualDeposit, UserDepositAddress
from apps.payments.verification import (
    ScanResult, VerificationResult, auto_detect_supported,
    scan_address_txs)
from apps.wallets.models import Balance

BTC_ADDR = 'bc1q6y4dw8ayeuw66vez2tz6k3xjcqdqgpsnnfqz7m'
BTC_OTHER = 'bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq'
TX1 = 'a' * 64
TX2 = 'b' * 64


def verified(amount='0.2', confirmations=3):
    return VerificationResult(
        outcome='verified', amount=Decimal(amount), output_index=0,
        output_indexes=[0], confirmations=confirmations,
        reason=f'{confirmations} confirmation(s)')


class ScanParserTests(SimpleTestCase):
    def test_btc_scan_filters_sweep_and_wrong_recipient(self):
        def fake(url, payload=None, headers=None):
            self.assertIn(f'/address/{BTC_ADDR}/txs', url)
            return [
                {'txid': TX1, 'vin': [{'prevout': {
                    'scriptpubkey_address': BTC_OTHER}}],
                 'vout': [{'scriptpubkey_address': BTC_ADDR,
                           'value': 20000000}]},
                # Operator sweep: spends from the deposit address,
                # change returns to it -- must be ignored.
                {'txid': TX2, 'vin': [{'prevout': {
                    'scriptpubkey_address': BTC_ADDR}}],
                 'vout': [{'scriptpubkey_address': BTC_ADDR,
                           'value': 5000}]},
                {'txid': 'c' * 64, 'vin': [],
                 'vout': [{'scriptpubkey_address': BTC_OTHER,
                           'value': 5000}]},
            ]
        with patch.object(verification, '_http_json', side_effect=fake):
            result = scan_address_txs('BTC', 'BTC', BTC_ADDR)
        self.assertEqual(result.outcome, 'ok')
        self.assertEqual(result.txids, [TX1])

    def test_api_down_is_transient_never_ok(self):
        def down(url, payload=None, headers=None):
            raise verification._Transient('HTTP 503')
        with patch.object(verification, '_http_json', side_effect=down):
            result = scan_address_txs('BTC', 'BTC', BTC_ADDR)
        self.assertEqual(result.outcome, 'transient')
        self.assertEqual(result.txids, [])

    def test_evm_token_scan_via_transfer_logs(self):
        user = '0x' + '11' * 20

        def fake(url, payload=None, headers=None):
            method = payload['method']
            if method == 'eth_blockNumber':
                return {'result': hex(20000)}
            if method == 'eth_getLogs':
                params = payload['params'][0]
                self.assertEqual(
                    params['topics'][2],
                    '0x' + '00' * 12 + '11' * 20)
                if params['fromBlock'] == hex(10000):
                    return {'result': [{
                        'transactionHash': '0x' + TX1,
                        'topics': [verification._TRANSFER_TOPIC,
                                   '0x' + '00' * 12 + '33' * 20,
                                   '0x' + '00' * 12 + '11' * 20]}]}
                return {'result': []}
            raise AssertionError(method)
        with patch.object(verification, '_http_json', side_effect=fake):
            result = scan_address_txs('USDT', 'ERC20', user)
        self.assertEqual(result.txids, ['0x' + TX1])

    def test_native_eth_needs_explorer_else_fallback(self):
        user = '0x' + '11' * 20
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('DEPOSIT_EXPLORER_API_URL_ERC20', None)
            self.assertFalse(auto_detect_supported('ETH', 'ERC20'))
            result = scan_address_txs('ETH', 'ERC20', user)
        self.assertEqual(result.outcome, 'unsupported')
        self.assertTrue(auto_detect_supported('USDT', 'ERC20'))
        self.assertTrue(auto_detect_supported('BTC', 'BTC'))

        def fake(url, payload=None, headers=None):
            return {'result': [
                {'hash': '0x' + TX1, 'to': user,
                 'from': '0x' + '33' * 20, 'value': '1000',
                 'isError': '0'},
                {'hash': '0x' + TX2, 'to': '0x' + '44' * 20,
                 'from': user, 'value': '1000', 'isError': '0'},
            ]}
        env = {'DEPOSIT_EXPLORER_API_URL_ERC20':
               'https://api.etherscan.io/api'}
        with patch.dict(os.environ, env):
            self.assertTrue(auto_detect_supported('ETH', 'ERC20'))
            with patch.object(verification, '_http_json',
                              side_effect=fake):
                result = scan_address_txs('ETH', 'ERC20', user)
        self.assertEqual(result.txids, ['0x' + TX1])

    def test_tron_usdt_and_xrp_tag_and_sol_and_ada_scans(self):
        tron_user = base58check_encode(b'\x41' + bytes(range(1, 21)))

        def tron_fake(url, payload=None, headers=None):
            self.assertIn('/transactions/trc20', url)
            return {'data': [
                {'transaction_id': TX1, 'to': tron_user,
                 'from': 'T' + 'x' * 33,
                 'token_info': {
                     'address': verification.TRON_USDT_CONTRACT}},
                {'transaction_id': TX2, 'to': 'T' + 'y' * 33,
                 'from': tron_user,
                 'token_info': {
                     'address': verification.TRON_USDT_CONTRACT}},
            ]}
        with patch.object(verification, '_http_json',
                          side_effect=tron_fake):
            result = scan_address_txs('USDT', 'TRC20', tron_user)
        self.assertEqual(result.txids, [TX1])

        def xrp_fake(url, payload=None, headers=None):
            return {'result': {'transactions': [
                {'tx_json': {'TransactionType': 'Payment',
                             'Destination': 'rUser', 'Account': 'rFrom',
                             'DestinationTag': 7, 'hash': TX1.upper()},
                 'meta': {'TransactionResult': 'tesSUCCESS'}},
                {'tx_json': {'TransactionType': 'Payment',
                             'Destination': 'rUser', 'Account': 'rFrom',
                             'DestinationTag': 8, 'hash': TX2.upper()},
                 'meta': {'TransactionResult': 'tesSUCCESS'}},
            ]}}
        with patch.object(verification, '_http_json',
                          side_effect=xrp_fake):
            result = scan_address_txs('XRP', 'XRP', 'rUser',
                                      destination_tag=7)
        self.assertEqual(result.txids, [TX1.upper()])

        # Plain base58 (no checksum) encoding of 64 bytes = a
        # Solana-signature-shaped string.
        alphabet = ('123456789ABCDEFGHJKLMNPQRSTUVWXYZ'
                    'abcdefghijkmnopqrstuvwxyz')
        number = int.from_bytes(b'\x02' * 64, 'big')
        chars = ''
        while number:
            number, rem = divmod(number, 58)
            chars = alphabet[rem] + chars
        sig = chars

        def sol_fake(url, payload=None, headers=None):
            return {'result': [
                {'signature': sig, 'err': None},
                {'signature': sig, 'err': {'x': 1}},
            ]}
        with patch.object(verification, '_http_json',
                          side_effect=sol_fake):
            result = scan_address_txs('SOL', 'SOL', 'SomeAddress')
        self.assertEqual(result.txids, [sig])

        def ada_fake(url, payload=None, headers=None):
            return [{'tx_hash': TX1}, {'tx_hash': TX2}]
        with patch.object(verification, '_http_json',
                          side_effect=ada_fake):
            result = scan_address_txs('ADA', 'ADA', 'addr1xyz')
        self.assertEqual(result.txids, [TX1, TX2])


class AutoDetectFlowTests(TestCase):
    def setUp(self):
        self.account = GoalignAccount.objects.create(
            email='auto@example.com')
        self.row = UserDepositAddress.objects.create(
            account=self.account, asset='BTC', network='BTC',
            address=BTC_ADDR, source='hd', derivation_index=1)
        self.scan_mock = patch.object(
            manual_deposits, 'scan_address_txs',
            return_value=ScanResult(outcome='ok', txids=[TX1])).start()
        self.verify_mock = patch.object(
            manual_deposits, 'verify_deposit_tx',
            return_value=verified(confirmations=1)).start()
        self.addCleanup(patch.stopall)

    def balance(self):
        row = Balance.objects.filter(
            user_id=self.account.id, asset='BTC',
            account_type='spot').first()
        return row.available if row else Decimal('0')

    def test_scan_creates_pending_then_credits_at_3_idempotent(self):
        stats = scan_deposit_addresses()
        self.assertEqual(stats['created'], 1)
        dep = ManualDeposit.objects.get()
        self.assertEqual(dep.proof_note, 'auto-detected')
        self.assertEqual(dep.amount, Decimal('0'))
        self.assertEqual(dep.status, 'pending')
        self.assertEqual(dep.confirmations, 1)
        self.assertFalse(dep.credited)
        self.assertEqual(self.balance(), Decimal('0'))

        # Rescan: no duplicate record, no double credit.
        stats = scan_deposit_addresses()
        self.assertEqual(stats['created'], 0)
        self.assertEqual(stats['already_known'], 1)
        self.assertEqual(ManualDeposit.objects.count(), 1)

        # Poller re-check at 3 confirmations credits on-chain amount.
        self.verify_mock.return_value = verified(confirmations=3)
        verify_and_maybe_credit(dep.id)
        verify_and_maybe_credit(dep.id)
        stats = scan_deposit_addresses()
        self.assertEqual(stats['created'], 0)
        dep.refresh_from_db()
        self.assertTrue(dep.credited)
        self.assertEqual(self.balance(), Decimal('0.2'))
        self.assertEqual(ManualDeposit.objects.count(), 1)

    def test_scan_api_down_creates_nothing_credits_nothing(self):
        self.scan_mock.return_value = ScanResult(
            outcome='transient', reason='HTTP 503')
        stats = scan_deposit_addresses()
        self.assertEqual(stats['transient_errors'], 1)
        self.assertEqual(stats['created'], 0)
        self.assertEqual(ManualDeposit.objects.count(), 0)
        self.assertEqual(self.balance(), Decimal('0'))

    def test_optional_txid_path_without_amount_still_works(self):
        # Pasted txid with spaces, no amount: accepted, verified,
        # credited for the on-chain amount only.
        self.verify_mock.return_value = verified(confirmations=3)
        dep, error, status = create_manual_deposit(self.account, {
            'asset': 'BTC', 'network': 'BTC',
            'tx_reference': ' ' + TX1[:32] + ' ' + TX1[32:] + '\n',
        })
        self.assertIsNone(error)
        self.assertEqual(status, 201)
        self.assertTrue(dep.credited)
        self.assertEqual(self.balance(), Decimal('0.2'))

    def test_gibberish_txid_gets_friendly_error(self):
        dep, error, status = create_manual_deposit(self.account, {
            'asset': 'BTC', 'network': 'BTC',
            'tx_reference': 'Fshgdghjhgjf9000000000',
        })
        self.assertIsNone(dep)
        self.assertEqual(status, 400)
        self.assertIn('complete transaction ID', error)
