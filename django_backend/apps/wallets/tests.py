from decimal import Decimal
from django.test import TransactionTestCase
from django.db import connection, transaction, IntegrityError
from django.contrib.auth import get_user_model
from apps.wallets.models import WithdrawalRequest, Balance
from apps.ledger.services import lock_funds, post_ledger_transaction
from apps.authentication.test_helpers import enrol_totp, totp_code

User = get_user_model()

class WalletFinancialTests(TransactionTestCase):
    def setUp(self):
        with connection.cursor() as cursor:
            cursor.execute("TRUNCATE TABLE ledger_entries, ledger_transactions, balances, users CASCADE")
        self.user1 = User.objects.create(username='user1')
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO users (id, email) VALUES (%s, %s)", [self.user1.id, 'user1@test.com'])
            
        post_ledger_transaction(
            reference_id='INIT_FUND_1',
            transaction_type='MOCK_DEPOSIT',
            description='Initial funding',
            entries=[
                {'user': None, 'account_type': 'system', 'asset': 'USDT', 'direction': 'debit', 'amount': Decimal('100.00')},
                {'user': self.user1, 'account_type': 'spot', 'asset': 'USDT', 'direction': 'credit', 'amount': Decimal('100.00')}
            ]
        )
        post_ledger_transaction(
            reference_id='INIT_FUND_FUT',
            transaction_type='MOCK_DEPOSIT',
            description='Initial funding futures',
            entries=[
                {'user': None, 'account_type': 'system', 'asset': 'USDT', 'direction': 'debit', 'amount': Decimal('50.00')},
                {'user': self.user1, 'account_type': 'futures', 'asset': 'USDT', 'direction': 'credit', 'amount': Decimal('50.00')}
            ]
        )

    def test_account_type_isolation(self):
        spot_bal = Balance.objects.get(user=self.user1, asset='USDT', account_type='spot')
        fut_bal = Balance.objects.get(user=self.user1, asset='USDT', account_type='futures')
        
        self.assertEqual(spot_bal.available, Decimal('100.00'))
        self.assertEqual(fut_bal.available, Decimal('50.00'))
        
        # We can't spend from spot what we have in futures
        with self.assertRaises(Exception):
            post_ledger_transaction(
                reference_id='FAIL_SPEND',
                transaction_type='SPEND',
                description='Spend',
                entries=[
                    {'user': self.user1, 'account_type': 'spot', 'asset': 'USDT', 'direction': 'debit', 'amount': Decimal('120.00')},
                    {'user': None, 'account_type': 'system', 'asset': 'USDT', 'direction': 'credit', 'amount': Decimal('120.00')}
                ]
            )

    def test_withdrawal_state_transitions(self):
        wr = WithdrawalRequest.objects.create(
            user=self.user1,
            asset='USDT',
            amount=Decimal('10.00'),
            address='0x123',
            network='ERC20',
            status='pending',
            idempotency_key='wd1'
        )
        
        # Test missing provider_txid trigger block
        with self.assertRaises(Exception) as e:
            with transaction.atomic():
                wr.status = 'completed'
                wr.save()
        self.assertIn('Cannot mark withdrawal', str(e.exception))
        
        # Test success
        wr.status = 'completed'
        wr.provider_txid = '0xtxid'
        wr.save()
        self.assertEqual(wr.status, 'completed')
        
    def test_withdrawal_invalid_state(self):
        # Database checks status IN ('pending', 'processing', 'completed', 'rejected')
        with self.assertRaises(Exception):
            with transaction.atomic():
                WithdrawalRequest.objects.create(
                    user=self.user1,
                    asset='USDT',
                    amount=Decimal('10.00'),
                    address='0x123',
                    network='ERC20',
                    status='unknown_state',
                    idempotency_key='wd2'
                )


# ---------------------------------------------------------------------
# Audit v2 H7: single row-locked withdrawal path across surfaces,
# txid format/uniqueness, fiat rail disabled, destination validation.
# ---------------------------------------------------------------------
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import Client, TestCase
from rest_framework.test import APIClient

from apps.authentication.models import AccountSecurity, GoalignAccount
from apps.ledger.models import LedgerTransaction

TRON_ADDRESS = 'TA4Y62o6YC2Zsck9rZVGTvqW1AQ7X9zTnj'
WD_PASSWORD = 'Str0ng!Passw0rd#42'


class WithdrawalIntegrityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = self._register('wd-user@example.com')
        self.admin = self._register('wd-admin@example.com')
        GoalignAccount.objects.filter(
            id=self.admin['user']['id']).update(is_admin=True)
        enrol_totp(self.admin['user']['id'])
        self.account_id = self.user['user']['id']
        AccountSecurity.objects.update_or_create(
            account_id=self.account_id,
            defaults={'email_verified': True})
        Balance.objects.update_or_create(
            user_id=self.account_id, asset='USDT', account_type='spot',
            defaults={'total': Decimal('1000'),
                      'available': Decimal('1000'),
                      'locked': Decimal('0')})

    def _register(self, email):
        response = self.client.post(
            '/api/auth/register',
            {'email': email, 'password': WD_PASSWORD}, format='json')
        assert response.status_code == 201, response.data
        AccountSecurity.objects.update_or_create(
            account_id=response.data['user']['id'],
            defaults={'email_verified': True})  # mark_verified fixture
        return response.data

    def _auth(self, tokens):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

    def _withdraw(self, **overrides):
        self._auth(self.user)
        body = {'asset': 'USDT', 'amount': '100',
                'address': TRON_ADDRESS, 'network': 'TRC20'}
        body.update(overrides)
        return self.client.post('/api/wallet/withdraw', body, format='json')

    def _admin_action(self, wd_uuid, action, **body):
        body.setdefault('totp_code', totp_code())
        self._auth(self.admin)
        return self.client.post(
            f'/api/admin/withdrawals/{wd_uuid}/{action}', body,
            format='json')

    def _django_admin_client(self):
        staff = User.objects.create_user(
            username='wd-django-admin', email='wd-django@example.com',
            password=WD_PASSWORD, is_staff=True)
        staff.groups.add(Group.objects.get_or_create(name='ADMIN')[0])
        staff_account, _ = GoalignAccount.objects.get_or_create(
            email=staff.email, defaults={'is_admin': True})
        enrol_totp(staff_account.id)
        client = Client()
        client.force_login(staff)
        return client

    def test_fiat_and_invalid_destination_rejected(self):
        response = self._withdraw(
            payout_method='mobile_money', fiat_currency='NGN',
            account_number='+2348000000000')
        self.assertEqual(response.status_code, 503, response.data)
        self.assertEqual(
            response.data.get('code'), 'payout_method_disabled')
        # Pair not allowlisted / bad checksum address / NaN amount.
        self.assertEqual(
            self._withdraw(asset='BTC').status_code, 400)
        self.assertEqual(
            self._withdraw(address='T' + 'x' * 33).status_code, 400)
        self.assertEqual(self._withdraw(amount='NaN').status_code, 400)
        bal = Balance.objects.get(
            user_id=self.account_id, asset='USDT', account_type='spot')
        self.assertEqual(bal.available, Decimal('1000'))

    def test_double_refund_across_surfaces_refunds_once(self):
        wd_uuid = self._withdraw().data['withdrawalId']
        bal = Balance.objects.get(
            user_id=self.account_id, asset='USDT', account_type='spot')
        self.assertEqual(bal.available, Decimal('900'))

        # React admin rejects -> refund.
        response = self._admin_action(wd_uuid, 'reject', reason='no')
        self.assertEqual(response.status_code, 200, response.data)
        # Django admin rejects again -> refused, no second refund.
        self._django_admin_client().post('/admin/api/withdrawal-action/', {
            'withdrawal_uuid': wd_uuid, 'action': 'reject',
            'totp_code': totp_code(),
        })
        # React approve after reject -> conflict, not paid + refunded.
        response = self._admin_action(
            wd_uuid, 'approve', provider_txid='d' * 64)
        self.assertEqual(response.status_code, 409, response.data)

        bal.refresh_from_db()
        self.assertEqual(bal.available, Decimal('1000'))
        self.assertEqual(
            LedgerTransaction.objects.filter(
                reference_id=f'WD_REFUND_{wd_uuid}').count(), 1)
        wd = WithdrawalRequest.objects.get(withdrawal_uuid=wd_uuid)
        self.assertEqual(wd.status, 'rejected')

    def test_txid_format_and_reuse_across_withdrawals(self):
        first = self._withdraw().data['withdrawalId']
        second = self._withdraw(amount='50').data['withdrawalId']
        # Malformed txid for TRC20.
        self.assertEqual(
            self._admin_action(
                first, 'approve', provider_txid='0xreal-txid'
            ).status_code, 400)
        txid = 'e' * 64
        self.assertEqual(
            self._admin_action(
                first, 'approve', provider_txid=txid).status_code, 200)
        # Same txid (case/0x variant) cannot complete a second one.
        response = self._admin_action(
            second, 'approve', provider_txid='0x' + txid.upper())
        self.assertEqual(response.status_code, 409, response.data)
        wd = WithdrawalRequest.objects.get(withdrawal_uuid=second)
        self.assertEqual(wd.status, 'pending')
