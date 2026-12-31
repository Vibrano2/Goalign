"""Deposit verification tests: on-chain proof or no credit.

All chain APIs are mocked; no live network, no real funds.
"""
import os
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.authentication.models import AccountSecurity, GoalignAccount
from apps.authentication.test_helpers import enrol_totp, totp_code
from apps.ledger.models import LedgerTransaction
from apps.payments.hd import base58check_encode
from apps.payments.manual_deposits import verify_and_maybe_credit
from apps.payments.models import (
    DepositAddressConfig, DepositAddressPool, ManualDeposit,
    UserDepositAddress)
from apps.payments.verification import VerificationResult
from apps.wallets.models import Balance

PASSWORD = 'Str0ng!Passw0rd#42'
# Valid-checksum TRC20 fixtures (synthetic payloads, not real wallets).
TRON_ADDRESS = 'TA4Y62o6YC2Zsck9rZVGTvqW1AQ7X9zTnj'
TRON_ADDRESS_2 = base58check_encode(b'\x41' + bytes(range(21, 41)))
TX1 = 'a' * 64
TX2 = 'b' * 64


def register(client, email):
    response = client.post(
        '/api/auth/register',
        {'email': email, 'password': PASSWORD}, format='json')
    assert response.status_code == 201, response.data
    AccountSecurity.objects.update_or_create(
        account_id=response.data['user']['id'],
        defaults={'email_verified': True})  # mark_verified fixture
    return response.data


def auth(client, tokens):
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")


def verified(amount='97.5', confirmations=3, output_index=0):
    return VerificationResult(
        outcome='verified', amount=Decimal(amount),
        output_index=output_index, output_indexes=[output_index],
        confirmations=confirmations,
        reason=f'{confirmations} confirmation(s)')


def transient(reason='verification API unreachable'):
    return VerificationResult(outcome='transient', reason=reason)


class ManualDepositTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'depositor@example.com')
        self.admin = register(self.client, 'dep-admin@example.com')
        GoalignAccount.objects.filter(
            id=self.admin['user']['id']).update(is_admin=True)
        enrol_totp(self.admin['user']['id'])
        # Per-user address pool (no shared platform address anymore).
        DepositAddressPool.objects.create(
            asset='USDT', network='TRC20', address=TRON_ADDRESS)
        DepositAddressPool.objects.create(
            asset='USDT', network='TRC20', address=TRON_ADDRESS_2)
        self.verify_mock = patch(
            'apps.payments.manual_deposits.verify_deposit_tx',
            return_value=transient()).start()
        self.addCleanup(patch.stopall)

    def submit(self, tokens=None, **overrides):
        auth(self.client, tokens or self.user)
        body = {
            'asset': 'USDT', 'network': 'TRC20', 'amount': '100',
            'tx_reference': TX1, 'proof_note': 'sent from exchange',
        }
        body.update(overrides)
        return self.client.post(
            '/api/wallet/deposit/manual', body, format='json')

    def approve(self, deposit_id, tokens=None, **body):
        body.setdefault('totp_code', totp_code())
        auth(self.client, tokens or self.admin)
        return self.client.post(
            f'/api/admin/deposits/manual/{deposit_id}/approve',
            body, format='json')

    def balance(self, tokens=None, asset='USDT'):
        return Balance.objects.get(
            user_id=(tokens or self.user)['user']['id'], asset=asset,
            account_type='spot').available

    def test_wrong_typed_amount_credits_onchain_amount_only(self):
        self.verify_mock.return_value = verified(amount='97.5')
        response = self.submit(amount='100')
        self.assertEqual(response.status_code, 201, response.data)
        dep = ManualDeposit.objects.get()
        self.assertEqual(dep.status, 'approved')
        self.assertTrue(dep.credited)
        self.assertEqual(dep.onchain_amount, Decimal('97.5'))
        self.assertEqual(dep.verified_amount, Decimal('97.5'))
        # Starter 10000 + on-chain 97.5, never the typed 100.
        self.assertEqual(self.balance(), Decimal('10097.5'))

    def test_unconfirmed_stays_pending_then_credits_at_3(self):
        self.verify_mock.return_value = verified(confirmations=1)
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.data)
        dep = ManualDeposit.objects.get()
        self.assertEqual(dep.status, 'pending')
        self.assertEqual(
            dep.verification_status, 'pending_confirmation')
        self.assertEqual(dep.confirmations, 1)
        self.assertFalse(dep.credited)
        self.assertEqual(self.balance(), Decimal('10000'))
        # Poller re-check at 3 confirmations credits exactly once.
        self.verify_mock.return_value = verified(confirmations=3)
        verify_and_maybe_credit(dep.id)
        verify_and_maybe_credit(dep.id)
        dep.refresh_from_db()
        self.assertTrue(dep.credited)
        self.assertEqual(self.balance(), Decimal('10097.5'))
        self.assertEqual(LedgerTransaction.objects.filter(
            reference_id=f'MANUAL_DEP_{dep.id}').count(), 1)

    def test_api_down_never_credits(self):
        self.verify_mock.return_value = transient()
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.data)
        dep = ManualDeposit.objects.get()
        self.assertEqual(dep.status, 'pending')
        self.assertEqual(dep.verification_status, 'unverified')
        self.assertFalse(dep.credited)
        self.assertEqual(self.balance(), Decimal('10000'))
        # Admin cannot force-credit while the API is down.
        response = self.approve(dep.id)
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(self.balance(), Decimal('10000'))

    def test_admin_amount_alone_never_credits(self):
        # Typing an amount without a verified paying txid must
        # never credit (verification API is down in this test).
        dep_id = self.submit().data['deposit']['id']
        response = self.approve(dep_id, verified_amount='100')
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(self.balance(), Decimal('10000'))

    def test_admin_reverify_credits_only_when_onchain_verified(self):
        dep_id = self.submit().data['deposit']['id']
        self.verify_mock.return_value = verified(amount='42')
        response = self.approve(dep_id)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.balance(), Decimal('10042'))
        self.assertTrue(AuditLog.objects.filter(
            action='MANUAL_DEPOSIT_ADMIN_VALIDATED_CREDITED').exists())
        # Double approve conflicts, no double credit.
        self.assertEqual(self.approve(dep_id).status_code, 409)
        self.assertEqual(self.balance(), Decimal('10042'))

    def test_reused_tx_output_rejected_for_other_user(self):
        self.verify_mock.return_value = verified()
        self.assertEqual(self.submit().status_code, 201)
        other = register(self.client, 'other@example.com')
        # Same tx, same output, different user/address: the output
        # is already claimed, so this can never credit.
        response = self.submit(tokens=other, amount='999')
        self.assertEqual(response.status_code, 201, response.data)
        other_dep = ManualDeposit.objects.get(
            account_id=other['user']['id'])
        self.assertEqual(other_dep.verification_status, 'failed')
        self.assertFalse(other_dep.credited)
        self.assertEqual(
            self.balance(tokens=other), Decimal('10000'))
        # Same user exact resubmission conflicts outright.
        response = self.submit(tx_reference='0x' + TX1.upper())
        self.assertEqual(response.status_code, 409, response.data)

    def test_same_tx_different_outputs_both_credit(self):
        other = register(self.client, 'second@example.com')

        def fake_verify(asset, network, txid, address,
                        destination_tag=None):
            index = 0 if address == TRON_ADDRESS else 1
            return verified(amount='10', output_index=index)

        self.verify_mock.side_effect = fake_verify
        self.assertEqual(self.submit(amount='10').status_code, 201)
        self.assertEqual(
            self.submit(tokens=other, amount='10').status_code, 201)
        self.assertEqual(self.balance(), Decimal('10010'))
        self.assertEqual(self.balance(tokens=other), Decimal('10010'))

    def test_wrong_recipient_and_block_hash_fail_visibly(self):
        self.verify_mock.return_value = VerificationResult(
            outcome='failed',
            reason='Transaction does not pay your assigned '
                   'deposit address.')
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.data)
        dep = ManualDeposit.objects.get()
        self.assertEqual(dep.verification_status, 'failed')
        self.assertEqual(dep.status, 'pending')
        self.assertFalse(dep.credited)
        self.assertEqual(self.balance(), Decimal('10000'))
        self.assertEqual(
            response.data['deposit']['verification_status'], 'failed')

    def test_pair_channel_and_amount_validation(self):
        # Asset/network pair not allowlisted.
        self.assertEqual(
            self.submit(asset='BTC', network='TRC20').status_code, 400)
        # Allowlisted pair but no address route configured
        # (no xpub, no pool, no shared config): fail closed.
        self.assertEqual(
            self.submit(asset='ETH', network='ERC20',
                        tx_reference='0x' + TX2).status_code, 400)
        self.assertEqual(
            self.submit(asset='BTC', network='BTC',
                        tx_reference=TX2).status_code, 400)
        # NaN used to 500; >8dp used to round silently.
        self.assertEqual(self.submit(amount='NaN').status_code, 400)
        self.assertEqual(
            self.submit(amount='1.000000001').status_code, 400)
        self.assertEqual(self.submit(amount='0').status_code, 400)
        self.assertEqual(self.submit(amount='0.5').status_code, 400)
        self.assertEqual(
            self.submit(amount='2000000').status_code, 400)
        self.assertEqual(
            self.submit(tx_reference='not-a-hash').status_code, 400)
        self.assertEqual(
            self.submit(proof_note='x' * 1001).status_code, 400)
        self.assertEqual(ManualDeposit.objects.count(), 0)

    def test_unique_address_per_user_and_pending_cap(self):
        other = register(self.client, 'unique@example.com')
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.data)
        dep = ManualDeposit.objects.get(
            account_id=self.user['user']['id'])
        self.assertEqual(dep.destination_address, TRON_ADDRESS)
        self.assertEqual(
            response.data['deposit']['destination_address'],
            TRON_ADDRESS)
        # Second user gets a different address from the pool.
        auth(self.client, other)
        channels = self.client.get(
            '/api/wallet/deposit/manual').data['channels']
        usdt = [c for c in channels if c['asset'] == 'USDT'
                and c['network'] == 'TRC20'][0]
        self.assertEqual(usdt['address'], TRON_ADDRESS_2)
        self.assertNotEqual(usdt['address'], TRON_ADDRESS)
        # Pending cap still applies (mock = transient/pending).
        for i in range(4):
            self.assertEqual(
                self.submit(tx_reference=f'{i + 1:064x}').status_code,
                201)
        self.assertEqual(
            self.submit(tx_reference='f' * 64).status_code, 429)


class HdAddressTests(TestCase):
    """Watch-only xpub derivation gives unique BTC addresses."""

    # Synthetic extended public key (generator point + fixed chain
    # code); not a real wallet. Built in-test, never a private key.
    def _test_xpub(self):
        from apps.payments.hd import _G, _serialize_pubkey
        payload = ((0x04B24746).to_bytes(4, 'big') + bytes([3])
                   + b'\x00' * 4 + (0).to_bytes(4, 'big')
                   + bytes(range(32)) + _serialize_pubkey(_G))
        return base58check_encode(payload)

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'hd1@example.com')
        self.other = register(self.client, 'hd2@example.com')

    def test_unique_derived_btc_addresses(self):
        with patch.dict(os.environ,
                        {'DEPOSIT_XPUB_BTC': self._test_xpub()}):
            auth(self.client, self.user)
            channels = self.client.get(
                '/api/wallet/deposit/manual').data['channels']
            btc = [c for c in channels if c['asset'] == 'BTC']
            self.assertEqual(len(btc), 1)
            self.assertTrue(btc[0]['address'].startswith('bc1q'))
            auth(self.client, self.other)
            channels2 = self.client.get(
                '/api/wallet/deposit/manual').data['channels']
            btc2 = [c for c in channels2 if c['asset'] == 'BTC'][0]
            self.assertNotEqual(btc[0]['address'], btc2['address'])
            row = UserDepositAddress.objects.get(
                account_id=self.user['user']['id'], asset='BTC')
            self.assertEqual(row.source, 'hd')
            self.assertEqual(
                row.derivation_index, self.user['user']['id'])

    def test_no_xpub_no_pool_fails_closed(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('DEPOSIT_XPUB_BTC', None)
            auth(self.client, self.user)
            channels = self.client.get(
                '/api/wallet/deposit/manual').data['channels']
            btc = [c for c in channels if c['asset'] == 'BTC']
            self.assertEqual(len(btc), 1)
            self.assertEqual(btc[0]['mode'], 'unavailable')
            self.assertIsNone(btc[0]['address'])
            response = self.client.post(
                '/api/wallet/deposit/manual',
                {'asset': 'BTC', 'network': 'BTC', 'amount': '0.1',
                 'tx_reference': TX1}, format='json')
            self.assertEqual(response.status_code, 400)


class DepositAddressConfigTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.admin = register(self.client, 'addr-admin@example.com')
        GoalignAccount.objects.filter(
            id=self.admin['user']['id']).update(is_admin=True)
        enrol_totp(self.admin['user']['id'])
        auth(self.client, self.admin)

    def save(self, **overrides):
        body = {
            'asset': 'USDT', 'network': 'TRC20',
            'address': TRON_ADDRESS, 'confirm_address': TRON_ADDRESS,
            'totp_code': totp_code(),
        }
        body.update(overrides)
        return self.client.post(
            '/api/admin/deposit-addresses', body, format='json')

    def test_validation_confirmation_and_audit(self):
        # Bad checksum / wrong network format.
        self.assertEqual(
            self.save(address='T' + 'x' * 33,
                      confirm_address='T' + 'x' * 33).status_code, 400)
        # Pair not allowlisted.
        self.assertEqual(
            self.save(asset='BTC').status_code, 400)
        # Confirmation must re-enter the address identically.
        self.assertEqual(
            self.save(confirm_address='').status_code, 400)
        self.assertEqual(
            self.save(confirm_address=TRON_ADDRESS[:-1] + 'x').status_code,
            400)
        response = self.save()
        self.assertEqual(response.status_code, 201, response.data)
        entry = AuditLog.objects.get(action='DEPOSIT_ADDRESS_CHANGED')
        self.assertIsNone(entry.metadata['old_address'])
        self.assertEqual(entry.metadata['new_address'], TRON_ADDRESS)

    def test_deactivate_blocks_submissions_and_reactivate(self):
        config_id = self.save().data['address']['id']
        response = self.client.post(
            f'/api/admin/deposit-addresses/{config_id}/deactivate',
            {'totp_code': totp_code()}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['address']['is_active'])
        self.assertTrue(AuditLog.objects.filter(
            action='DEPOSIT_ADDRESS_DEACTIVATED').exists())

        user = register(self.client, 'blocked@example.com')
        auth(self.client, user)
        response = self.client.post(
            '/api/wallet/deposit/manual',
            {'asset': 'USDT', 'network': 'TRC20', 'amount': '10',
             'tx_reference': TX1}, format='json')
        self.assertEqual(response.status_code, 400)

        auth(self.client, self.admin)
        response = self.client.post(
            f'/api/admin/deposit-addresses/{config_id}/reactivate',
            {'totp_code': totp_code()}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['address']['is_active'])



class DepositAddressEndpointTests(TestCase):
    """Deposit-address returns the user's unique address, never 500s."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'addr@example.com')
        DepositAddressPool.objects.create(
            asset='USDT', network='TRC20', address=TRON_ADDRESS)

    def test_channels_and_matching_address(self):
        auth(self.client, self.user)
        response = self.client.get('/api/wallet/deposit-address')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['manual'])
        available = [c for c in response.data['channels']
                     if c['mode'] != 'unavailable']
        self.assertEqual(len(available), 1)
        self.assertEqual(available[0]['mode'], 'per_user_auto')
        response = self.client.get(
            '/api/wallet/deposit-address?coin=USDT&network=TRC20')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['address'], TRON_ADDRESS)

    def test_unknown_pair_is_honest_404(self):
        auth(self.client, self.user)
        response = self.client.get(
            '/api/wallet/deposit-address?coin=BTC&network=BTC')
        self.assertEqual(response.status_code, 404, response.data)
        self.assertIn('channels', response.data)
