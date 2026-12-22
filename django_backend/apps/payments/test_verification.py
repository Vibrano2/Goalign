"""Unit tests for on-chain verifiers with mocked chain APIs.

No live network calls: ``_http_json`` is patched with canned
explorer/RPC payloads (testnet-shaped fixtures).
"""
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.payments import verification
from apps.payments.hd import (
    ExtendedPublicKey, base58check_encode, derive_address, keccak256)
from apps.payments.verification import verify_deposit_tx

BTC_ADDR = 'bc1q6y4dw8ayeuw66vez2tz6k3xjcqdqgpsnnfqz7m'
BTC_OTHER = 'bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq'
TXID = 'f' * 64


def esplora_tx(outputs, confirmed=True, block_height=100):
    return {
        'txid': TXID,
        'vout': [{'scriptpubkey_address': addr, 'value': value}
                 for addr, value in outputs],
        'status': {'confirmed': confirmed,
                   'block_height': block_height if confirmed else None},
    }


class BitcoinVerifierTests(SimpleTestCase):
    def run_verify(self, http_side_effect, address=BTC_ADDR):
        with patch.object(verification, '_http_json',
                          side_effect=http_side_effect):
            return verify_deposit_tx('BTC', 'BTC', TXID, address)

    def test_pays_user_amount_and_confirmations(self):
        def fake(url, payload=None, headers=None):
            if url.endswith('/blocks/tip/height'):
                return 102
            return esplora_tx([(BTC_OTHER, 5000), (BTC_ADDR, 20000000)])
        result = self.run_verify(fake)
        self.assertEqual(result.outcome, 'verified')
        self.assertEqual(result.amount, Decimal('0.2'))
        self.assertEqual(result.output_index, 1)
        self.assertEqual(result.confirmations, 3)
        self.assertTrue(result.ready_to_credit)

    def test_wrong_recipient_fails(self):
        # The production incident shape: a real public tx that pays
        # someone else must never verify for this user.
        def fake(url, payload=None, headers=None):
            return esplora_tx([(BTC_OTHER, 1000000000)])
        result = self.run_verify(fake)
        self.assertEqual(result.outcome, 'failed')
        self.assertIn('does not pay', result.reason)
        self.assertFalse(result.ready_to_credit)

    def test_block_hash_is_not_a_txid(self):
        def fake(url, payload=None, headers=None):
            if '/tx/' in url:
                raise verification._NotFound(url)
            return {'id': TXID, 'height': 170}  # it is a block
        result = self.run_verify(fake)
        self.assertEqual(result.outcome, 'failed')
        self.assertIn('block hash', result.reason)

    def test_unconfirmed_and_api_down_are_not_credited(self):
        def unconfirmed(url, payload=None, headers=None):
            return esplora_tx([(BTC_ADDR, 1000)], confirmed=False)
        result = self.run_verify(unconfirmed)
        self.assertEqual(result.outcome, 'verified')
        self.assertEqual(result.confirmations, 0)
        self.assertFalse(result.ready_to_credit)

        def down(url, payload=None, headers=None):
            raise verification._Transient('HTTP 503')
        result = self.run_verify(down)
        self.assertEqual(result.outcome, 'transient')
        self.assertFalse(result.ready_to_credit)

    def test_not_found_is_transient_not_failed(self):
        def fake(url, payload=None, headers=None):
            raise verification._NotFound(url)
        result = self.run_verify(fake)
        self.assertEqual(result.outcome, 'transient')


class EvmVerifierTests(SimpleTestCase):
    USER = '0x' + '11' * 20
    OTHER = '0x' + '22' * 20
    USDT = '0xdac17f958d2ee523a2206206994597c13d831ec7'

    def rpc_fake(self, logs, status='0x1', to=None, value='0x0'):
        def fake(url, payload=None, headers=None):
            method = payload['method']
            if method == 'eth_getTransactionByHash':
                return {'result': {'to': to, 'value': value,
                                   'blockNumber': '0x64'}}
            if method == 'eth_getTransactionReceipt':
                return {'result': {'status': status, 'logs': logs}}
            if method == 'eth_blockNumber':
                return {'result': '0x66'}  # 3 confirmations
            raise AssertionError(method)
        return fake

    def transfer_log(self, recipient, amount_raw, contract=None,
                     log_index='0x0'):
        return {
            'address': contract or self.USDT,
            'topics': [verification._TRANSFER_TOPIC,
                       '0x' + '00' * 12 + '33' * 20,
                       '0x' + '00' * 12 + recipient[2:]],
            'data': hex(amount_raw),
            'logIndex': log_index,
        }

    def test_usdt_transfer_to_user(self):
        fake = self.rpc_fake([self.transfer_log(self.USER, 97_500_000)])
        with patch.object(verification, '_http_json', side_effect=fake):
            result = verify_deposit_tx(
                'USDT', 'ERC20', '0x' + TXID, self.USER)
        self.assertEqual(result.outcome, 'verified')
        self.assertEqual(result.amount, Decimal('97.5'))
        self.assertEqual(result.confirmations, 3)

    def test_lookalike_token_and_wrong_recipient_fail(self):
        fake = self.rpc_fake([self.transfer_log(
            self.USER, 100_000_000, contract='0x' + '99' * 20)])
        with patch.object(verification, '_http_json', side_effect=fake):
            result = verify_deposit_tx(
                'USDT', 'ERC20', '0x' + TXID, self.USER)
        self.assertEqual(result.outcome, 'failed')

        fake = self.rpc_fake([self.transfer_log(self.OTHER, 100_000_000)])
        with patch.object(verification, '_http_json', side_effect=fake):
            result = verify_deposit_tx(
                'USDT', 'ERC20', '0x' + TXID, self.USER)
        self.assertEqual(result.outcome, 'failed')

    def test_native_eth_and_reverted(self):
        fake = self.rpc_fake([], to=self.USER,
                             value=hex(2 * 10 ** 18))
        with patch.object(verification, '_http_json', side_effect=fake):
            result = verify_deposit_tx(
                'ETH', 'ERC20', '0x' + TXID, self.USER)
        self.assertEqual(result.amount, Decimal('2'))

        fake = self.rpc_fake([], status='0x0', to=self.USER,
                             value=hex(10 ** 18))
        with patch.object(verification, '_http_json', side_effect=fake):
            result = verify_deposit_tx(
                'ETH', 'ERC20', '0x' + TXID, self.USER)
        self.assertEqual(result.outcome, 'failed')


class TronVerifierTests(SimpleTestCase):
    def test_usdt_trc20_transfer_log(self):
        from apps.payments.hd import base58check_encode as b58
        user = b58(b'\x41' + bytes(range(1, 21)))
        user_hex = (b'\x41' + bytes(range(1, 21))).hex()
        contract_hex = verification._tron_hex_address(
            verification.TRON_USDT_CONTRACT)

        def fake(url, payload=None, headers=None):
            if 'gettransactioninfobyid' in url:
                return {
                    'blockNumber': 100,
                    'receipt': {'result': 'SUCCESS'},
                    'log': [{
                        'address': contract_hex[2:],
                        'topics': [
                            verification._TRANSFER_TOPIC[2:],
                            '00' * 12 + '33' * 20,
                            '00' * 12 + user_hex[2:],
                        ],
                        'data': format(50_000_000, '064x'),
                    }],
                }
            if 'getnowblock' in url:
                return {'block_header': {'raw_data': {'number': 102}}}
            raise AssertionError(url)

        with patch.object(verification, '_http_json', side_effect=fake):
            result = verify_deposit_tx('USDT', 'TRC20', TXID, user)
        self.assertEqual(result.outcome, 'verified')
        self.assertEqual(result.amount, Decimal('50'))
        self.assertEqual(result.confirmations, 3)


class HdDerivationTests(SimpleTestCase):
    def test_keccak_vector(self):
        self.assertEqual(
            keccak256(b'').hex(),
            'c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470')

    def test_private_key_refused(self):
        with self.assertRaises(ValueError):
            ExtendedPublicKey.parse('xprv' + '1' * 100)

    def test_derivation_unique_and_deterministic(self):
        from apps.payments.hd import _G, _serialize_pubkey
        payload = ((0x04B24746).to_bytes(4, 'big') + bytes([3])
                   + b'\x00' * 4 + (0).to_bytes(4, 'big')
                   + bytes(range(32)) + _serialize_pubkey(_G))
        xpub = base58check_encode(payload)
        first, _ = derive_address(xpub, 'BTC', 1)
        again, _ = derive_address(xpub, 'BTC', 1)
        second, _ = derive_address(xpub, 'BTC', 2)
        self.assertEqual(first, again)
        self.assertNotEqual(first, second)
        self.assertTrue(first.startswith('bc1q'))

    def test_bip84_standard_external_chain_vector(self):
        # BIP84 test vector account zpub; m/0/0 must be the standard
        # first receive address so wallets can sweep deposits.
        zpub = ('zpub6qKJA3q4mhhZXBd8KWAFY31ekocT7Lt3QAhx93dquzk7Rv1e9'
                'ci8h1CLsXoYeMpjLf6XHMnYCtKyARmeh3hN4EAmgT8pNFtDqzevMe99X2J')
        address, path = derive_address(zpub, 'BTC', 0)
        self.assertEqual(path, 'm/0/0')
        self.assertEqual(
            address, 'bc1qcr8te4kr609gcawutmrza0j4xv80jy8z306fyu')


class UnsupportedPairTests(SimpleTestCase):
    def test_unverifiable_pair_fails_closed(self):
        result = verify_deposit_tx('BTC', 'TRC20', TXID, BTC_ADDR)
        self.assertEqual(result.outcome, 'failed')
        self.assertIn('disabled', result.reason)
