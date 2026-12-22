"""Audit v2 H4/H5/M4 regression tests: manual deposits and
deposit-address configuration."""
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.authentication.models import GoalignAccount
from apps.payments.models import DepositAddressConfig, ManualDeposit
from apps.wallets.models import Balance

PASSWORD = 'Str0ng!Passw0rd#42'
# Valid-checksum TRC20 test fixture (payload bytes 1..20; not a real
# wallet anyone controls).
TRON_ADDRESS = 'TA4Y62o6YC2Zsck9rZVGTvqW1AQ7X9zTnj'
TX1 = 'a' * 64
TX2 = 'b' * 64


def register(client, email):
    response = client.post(
        '/api/auth/register',
        {'email': email, 'password': PASSWORD}, format='json')
    assert response.status_code == 201, response.data
    return response.data


def auth(client, tokens):
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")


class ManualDepositTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'depositor@example.com')
        self.admin = register(self.client, 'dep-admin@example.com')
        GoalignAccount.objects.filter(
            id=self.admin['user']['id']).update(is_admin=True)
        self.channel = DepositAddressConfig.objects.create(
            asset='USDT', network='TRC20', address=TRON_ADDRESS,
            label='USDT (TRC20)', is_active=True)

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
        auth(self.client, tokens or self.admin)
        return self.client.post(
            f'/api/admin/deposits/manual/{deposit_id}/approve',
            body, format='json')

    def test_duplicate_tx_reference_rejected_across_accounts(self):
        self.assertEqual(self.submit().status_code, 201)
        # Same user, case/0x variant of the same hash.
        response = self.submit(tx_reference='0x' + TX1.upper())
        self.assertEqual(response.status_code, 409, response.data)
        # Different account claiming someone else's transfer.
        other = register(self.client, 'other@example.com')
        response = self.submit(tokens=other, amount='999')
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(ManualDeposit.objects.count(), 1)

    def test_pair_channel_and_amount_validation(self):
        # Asset/network pair not allowlisted.
        self.assertEqual(
            self.submit(asset='BTC', network='TRC20').status_code, 400)
        # Allowlisted pair but no active channel configured.
        self.assertEqual(
            self.submit(asset='ETH', network='ERC20',
                        tx_reference='0x' + TX2).status_code, 400)
        # NaN used to 500; >8dp used to round silently.
        self.assertEqual(self.submit(amount='NaN').status_code, 400)
        self.assertEqual(
            self.submit(amount='1.000000001').status_code, 400)
        self.assertEqual(self.submit(amount='0').status_code, 400)
        self.assertEqual(self.submit(amount='0.5').status_code, 400)  # min
        self.assertEqual(
            self.submit(amount='2000000').status_code, 400)  # max
        # Malformed tx hash for the network.
        self.assertEqual(
            self.submit(tx_reference='not-a-hash').status_code, 400)
        # Unbounded proof note.
        self.assertEqual(
            self.submit(proof_note='x' * 1001).status_code, 400)
        self.assertEqual(ManualDeposit.objects.count(), 0)

    def test_destination_snapshot_and_pending_cap(self):
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.data)
        dep = ManualDeposit.objects.get()
        self.assertEqual(dep.destination_address, TRON_ADDRESS)
        self.assertEqual(
            response.data['deposit']['destination_address'], TRON_ADDRESS)
        self.assertIn('tronscan.org',
                      response.data['deposit']['explorer_url'])
        for i in range(4):
            self.assertEqual(
                self.submit(tx_reference=f'{i + 1:064x}').status_code, 201)
        # 5 pending already: the next is capped.
        self.assertEqual(
            self.submit(tx_reference='f' * 64).status_code, 429)

    def test_approve_requires_verified_amount_and_credits_only_it(self):
        dep_id = self.submit().data['deposit']['id']
        # No verified amount: claimed amount is never credited as-is.
        self.assertEqual(self.approve(dep_id).status_code, 400)
        # Verified above claimed: refused.
        self.assertEqual(
            self.approve(dep_id, verified_amount='101').status_code, 400)
        self.assertEqual(
            self.approve(dep_id, verified_amount='NaN').status_code, 400)
        # Admin verified less arrived (fees/partial): credit that.
        response = self.approve(
            dep_id, verified_amount='97.5', admin_note='checked explorer')
        self.assertEqual(response.status_code, 200, response.data)
        balance = Balance.objects.get(
            user_id=self.user['user']['id'], asset='USDT',
            account_type='spot')
        # Starter paper balance (10000) + verified 97.5, not claimed 100.
        self.assertEqual(balance.available, Decimal('10097.5'))
        dep = ManualDeposit.objects.get(id=dep_id)
        self.assertEqual(dep.verified_amount, Decimal('97.5'))
        entry = AuditLog.objects.get(action='MANUAL_DEPOSIT_APPROVED')
        self.assertEqual(
            entry.target_account_id, self.user['user']['id'])
        self.assertEqual(entry.metadata['claimed_amount'], '100.00000000')
        self.assertEqual(entry.metadata['verified_amount'], '97.5')
        # Double approve conflicts.
        self.assertEqual(
            self.approve(dep_id, verified_amount='97.5').status_code, 409)

    def test_self_approval_blocked(self):
        dep_id = self.submit(tokens=self.admin).data['deposit']['id']
        response = self.approve(dep_id, verified_amount='100')
        self.assertEqual(response.status_code, 403, response.data)
        dep = ManualDeposit.objects.get(id=dep_id)
        self.assertEqual(dep.status, 'pending')
        # A different admin can approve it.
        admin2 = register(self.client, 'dep-admin2@example.com')
        GoalignAccount.objects.filter(
            id=admin2['user']['id']).update(is_admin=True)
        response = self.approve(
            dep_id, tokens=admin2, verified_amount='100')
        self.assertEqual(response.status_code, 200, response.data)


class DepositAddressConfigTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.admin = register(self.client, 'addr-admin@example.com')
        GoalignAccount.objects.filter(
            id=self.admin['user']['id']).update(is_admin=True)
        auth(self.client, self.admin)

    def save(self, **overrides):
        body = {
            'asset': 'USDT', 'network': 'TRC20',
            'address': TRON_ADDRESS, 'confirm_address': TRON_ADDRESS,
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
            {}, format='json')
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
            {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['address']['is_active'])


class DepositAddressEndpointTests(TestCase):
    """M1: deposit-address returns manual channels, never 500s."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'addr@example.com')
        DepositAddressConfig.objects.create(
            asset='USDT', network='TRC20', address=TRON_ADDRESS,
            label='USDT (TRC20)', is_active=True)

    def test_channels_and_matching_address(self):
        auth(self.client, self.user)
        response = self.client.get('/api/wallet/deposit-address')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['manual'])
        self.assertEqual(len(response.data['channels']), 1)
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
