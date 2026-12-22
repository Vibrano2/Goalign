"""Shared-address deposit mode tests (verified paste-txid).

All chain APIs are mocked; no live network, no real funds.
"""
import os
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.authentication.models import GoalignAccount
from apps.payments.manual_deposits import scan_deposit_addresses
from apps.payments.models import (
    DepositAddressConfig, DepositAddressPool, ManualDeposit)
from apps.payments.verification import VerificationResult
from apps.wallets.models import Balance

PASSWORD = 'Str0ng!Passw0rd#42'
# BIP84 test-vector address; synthetic fixture, not a real wallet.
SHARED_BTC = 'bc1qcr8te4kr609gcawutmrza0j4xv80jy8z306fyu'
SHARED_TRON = 'TA4Y62o6YC2Zsck9rZVGTvqW1AQ7X9zTnj'
TX1 = 'a' * 64
TX2 = 'b' * 64
# BIP84 test-vector account zpub (public test data).
TEST_ZPUB = ('zpub6qKJA3q4mhhZXBd8KWAFY31ekocT7Lt3QAhx93dquzk7Rv1e9'
             'ci8h1CLsXoYeMpjLf6XHMnYCtKyARmeh3hN4EAmgT8pNFtDqzevMe99X2J')


def register(client, email):
    response = client.post(
        '/api/auth/register',
        {'email': email, 'password': PASSWORD}, format='json')
    assert response.status_code == 201, response.data
    return response.data


def verified(amount='0.2', confirmations=3, output_index=0):
    return VerificationResult(
        outcome='verified', amount=Decimal(amount),
        output_index=output_index, output_indexes=[output_index],
        confirmations=confirmations,
        reason=f'{confirmations} confirmation(s)')


class SharedDepositTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'shared@example.com')
        DepositAddressConfig.objects.create(
            asset='BTC', network='BTC', address=SHARED_BTC,
            is_active=True)
        self.verify_mock = patch(
            'apps.payments.manual_deposits.verify_deposit_tx',
            return_value=verified()).start()
        self.addCleanup(patch.stopall)

    def auth(self, tokens=None):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {(tokens or self.user)['access']}")

    def channels(self, tokens=None):
        self.auth(tokens)
        response = self.client.get('/api/wallet/deposit/manual')
        assert response.status_code == 200, response.data
        return {(c['asset'], c['network']): c
                for c in response.data['channels']}

    def submit(self, tokens=None, **overrides):
        self.auth(tokens)
        body = {'asset': 'BTC', 'network': 'BTC', 'amount': '9.9',
                'tx_reference': TX1}
        body.update(overrides)
        return self.client.post(
            '/api/wallet/deposit/manual', body, format='json')

    def balance(self, tokens=None, asset='BTC'):
        row = Balance.objects.filter(
            user_id=(tokens or self.user)['user']['id'], asset=asset,
            account_type='spot').first()
        return row.available if row else Decimal('0')

    def test_shared_channel_shown_unavailable_is_coming_soon(self):
        channels = self.channels()
        btc = channels[('BTC', 'BTC')]
        self.assertEqual(btc['mode'], 'shared_txid')
        self.assertEqual(btc['address'], SHARED_BTC)
        self.assertFalse(btc['auto_detect'])
        self.assertFalse(btc['per_user_address'])
        # No address configured at all -> unavailable (Coming soon).
        usdt = channels[('USDT', 'TRC20')]
        self.assertEqual(usdt['mode'], 'unavailable')
        self.assertIsNone(usdt['address'])
        response = self.submit(asset='USDT', network='TRC20',
                               tx_reference=TX2)
        self.assertEqual(response.status_code, 400)

    def test_shared_submit_without_txid_rejected(self):
        response = self.submit(tx_reference='')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ManualDeposit.objects.count(), 0)
        response = self.submit(tx_reference='not-a-hash')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ManualDeposit.objects.count(), 0)

    def test_shared_wrong_recipient_never_credits(self):
        self.verify_mock.return_value = VerificationResult(
            outcome='failed',
            reason='Transaction does not pay the deposit address.')
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.data)
        dep = ManualDeposit.objects.get()
        self.assertEqual(dep.channel, 'shared')
        self.assertEqual(dep.destination_address, SHARED_BTC)
        self.assertEqual(dep.verification_status, 'failed')
        self.assertFalse(dep.credited)
        # Verifier was asked about the shared address.
        self.assertEqual(
            self.verify_mock.call_args[0][3], SHARED_BTC)

    def test_shared_valid_credits_onchain_amount_at_3(self):
        self.verify_mock.return_value = verified(
            amount='0.2', confirmations=1)
        response = self.submit(amount='9.9')
        self.assertEqual(response.status_code, 201, response.data)
        dep = ManualDeposit.objects.get()
        self.assertEqual(dep.channel, 'shared')
        self.assertFalse(dep.credited)
        self.assertEqual(dep.confirmations, 1)
        self.verify_mock.return_value = verified(
            amount='0.2', confirmations=3)
        from apps.payments.manual_deposits import (
            verify_and_maybe_credit)
        verify_and_maybe_credit(dep.id)
        dep.refresh_from_db()
        self.assertTrue(dep.credited)
        self.assertEqual(dep.verified_amount, Decimal('0.2'))
        self.assertEqual(self.balance(), Decimal('0.7'))  # 0.5 starter + 0.2

    def test_shared_reused_txid_rejected_for_other_user(self):
        self.assertEqual(self.submit().status_code, 201)
        other = register(self.client, 'shared-other@example.com')
        response = self.submit(tokens=other)
        self.assertEqual(response.status_code, 201, response.data)
        other_dep = ManualDeposit.objects.get(
            account_id=other['user']['id'])
        self.assertEqual(other_dep.verification_status, 'failed')
        self.assertFalse(other_dep.credited)
        self.assertEqual(self.balance(tokens=other), Decimal('0.5'))  # starter only

    def test_per_user_preferred_over_shared_when_xpub_set(self):
        with patch.dict(os.environ, {'DEPOSIT_XPUB_BTC': TEST_ZPUB}):
            btc = self.channels()[('BTC', 'BTC')]
            self.assertEqual(btc['mode'], 'per_user_auto')
            self.assertTrue(btc['per_user_address'])
            self.assertNotEqual(btc['address'], SHARED_BTC)
            response = self.submit()
            self.assertEqual(response.status_code, 201, response.data)
            dep = ManualDeposit.objects.get()
            self.assertEqual(dep.channel, 'per_user')
            self.assertEqual(dep.destination_address, btc['address'])

    def test_per_user_pool_preferred_over_shared(self):
        DepositAddressConfig.objects.create(
            asset='USDT', network='TRC20', address=SHARED_TRON,
            is_active=True)
        from apps.payments.hd import base58check_encode
        pool_address = base58check_encode(
            b'\x41' + bytes(range(21, 41)))
        DepositAddressPool.objects.create(
            asset='USDT', network='TRC20', address=pool_address)
        usdt = self.channels()[('USDT', 'TRC20')]
        self.assertEqual(usdt['mode'], 'per_user_auto')
        self.assertEqual(usdt['address'], pool_address)

    def test_poller_never_scans_shared_addresses(self):
        with patch(
                'apps.payments.manual_deposits.scan_address_txs') as scan:
            stats = scan_deposit_addresses()
        scan.assert_not_called()
        self.assertEqual(stats['addresses_scanned'], 0)
        self.assertEqual(ManualDeposit.objects.count(), 0)
