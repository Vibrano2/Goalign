"""VIP transfer limits + referral rewards (owner defaults
2026-12-31): USDT internal transfers count toward daily/monthly
package limits (VIP0 $100/$1,000, UTC reset), referrer earns 10%
of a referred user's VIP package price."""
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.member import (
    TransferLimitExceeded, enforce_transfer_limit,
    reverse_referral_reward, transfer_limit_state,
)
from apps.authentication.models import (
    AccountSecurity, GoalignAccount, MemberProfile, ReferralReward,
    VipActivation,
)
from apps.ledger.models import LedgerEntry
from apps.wallets.models import Balance

PASSWORD = 'Test!12345'
SAFE = 'Safe!12345'


def register(client, email, **extra):
    response = client.post(
        '/api/auth/register',
        {'email': email, 'password': PASSWORD, **extra}, format='json')
    assert response.status_code == 201, response.data
    AccountSecurity.objects.update_or_create(
        account_id=response.data['user']['id'],
        defaults={'email_verified': True})
    return response.data


def set_balance(account_id, asset, available, account_type='spot'):
    Balance.objects.update_or_create(
        user_id=account_id, asset=asset, account_type=account_type,
        defaults={'total': Decimal(available),
                  'available': Decimal(available), 'locked': Decimal('0')})


def seed_transfer_usage(account_id, amount, when, reference):
    """Backdated internal-transfer ledger debit. Raw insert because
    the ledger immutability trigger forbids updating created_at."""
    import uuid
    from django.db import connection
    tx_id = uuid.uuid4()
    with connection.cursor() as cursor:
        cursor.execute(
            'INSERT INTO ledger_transactions '
            '(id, reference_id, transaction_type, status, '
            'description, created_at) VALUES (%s, %s, %s, %s, %s, %s)',
            [str(tx_id), reference, 'INTERNAL_ACCOUNT_TRANSFER',
             'completed', 'seed', when])
    LedgerEntry.objects.create(
        ledger_transaction_id=tx_id, user_id=account_id,
        account_type='spot', asset='USDT', direction='debit',
        amount=Decimal(amount))
    LedgerEntry.objects.create(
        ledger_transaction_id=tx_id, user_id=account_id,
        account_type='futures', asset='USDT', direction='credit',
        amount=Decimal(amount))


def balance(account_id, asset='USDT', account_type='spot'):
    row = Balance.objects.filter(
        user_id=account_id, asset=asset,
        account_type=account_type).first()
    return row.available if row else Decimal('0')


class TransferLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'limits@example.com')
        self.account_id = self.user['user']['id']
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.user['access']}")
        set_balance(self.account_id, 'USDT', '5000')

    def transfer(self, amount, key, asset='USDT',
                 from_acc='spot', to_acc='futures'):
        return self.client.post('/api/wallet/transfer', {
            'asset': asset, 'amount': str(amount),
            'from_account': from_acc, 'to_account': to_acc,
            'idempotency_key': key,
        }, format='json')

    def test_vip0_daily_boundary_and_blocked_remaining(self):
        ok = self.transfer('100', 't-100')
        self.assertEqual(ok.status_code, 200, ok.data)
        blocked = self.transfer('0.01', 't-over')
        self.assertEqual(blocked.status_code, 400)
        self.assertEqual(blocked.data['code'], 'transfer_limit_exceeded')
        self.assertEqual(Decimal(blocked.data['daily_remaining']),
                         Decimal('0'))
        self.assertEqual(Decimal(blocked.data['monthly_remaining']),
                         Decimal('900'))
        # No partial: balances unchanged by the blocked transfer.
        self.assertEqual(balance(self.account_id), Decimal('4900'))
        self.assertEqual(
            balance(self.account_id, account_type='futures'),
            Decimal('100'))

    def test_idempotent_replay_does_not_double_count(self):
        self.assertEqual(self.transfer('60', 't-replay').status_code, 200)
        replay = self.transfer('60', 't-replay')
        self.assertEqual(replay.status_code, 200)
        self.assertTrue(replay.data['idempotent_replay'])
        account = GoalignAccount.objects.get(id=self.account_id)
        state = transfer_limit_state(account)
        self.assertEqual(state['daily_used'], Decimal('60'))
        # 40 more fits exactly, then blocked.
        self.assertEqual(self.transfer('40', 't-40').status_code, 200)
        self.assertEqual(self.transfer('1', 't-41').status_code, 400)

    def test_monthly_limit_blocks_even_with_daily_room(self):
        # Seed 950 USDT of usage earlier this month (not today) via
        # ledger rows, then a 60 transfer fits daily (100) but not
        # monthly remaining (50).
        account = GoalignAccount.objects.get(id=self.account_id)
        month_start = timezone.now().replace(
            day=1, hour=0, minute=0, second=0, microsecond=0)
        seed_transfer_usage(
            self.account_id, '950', month_start, 'XFER_SEED_MONTH')
        if timezone.now().day == 1:
            # Seed lands today too; daily would block first. Assert
            # the combined state instead of the monthly-only path.
            state = transfer_limit_state(account)
            self.assertEqual(state['monthly_remaining'], Decimal('50'))
            return
        blocked = self.transfer('60', 't-month')
        self.assertEqual(blocked.status_code, 400)
        self.assertEqual(Decimal(blocked.data['monthly_remaining']),
                         Decimal('50'))
        self.assertEqual(self.transfer('50', 't-month-ok').status_code,
                         200)

    def test_yesterday_usage_does_not_count_today(self):
        seed_transfer_usage(
            self.account_id, '100',
            timezone.now() - timedelta(days=1), 'XFER_SEED_YDAY')
        account = GoalignAccount.objects.get(id=self.account_id)
        state = transfer_limit_state(account)
        self.assertEqual(state['daily_used'], Decimal('0'))
        # Full daily 100 available again (monthly may include it).
        if timezone.now().day > 1:
            self.assertEqual(state['monthly_used'], Decimal('100'))

    def test_non_usdt_not_counted(self):
        set_balance(self.account_id, 'BTC', '2')
        res = self.transfer('1.5', 't-btc', asset='BTC')
        self.assertEqual(res.status_code, 200, res.data)
        account = GoalignAccount.objects.get(id=self.account_id)
        self.assertEqual(
            transfer_limit_state(account)['daily_used'], Decimal('0'))

    def test_admin_granted_vip_limits_by_level(self):
        GoalignAccount.objects.filter(id=self.account_id).update(
            vip_level=1)  # V1: 10/day, 30/month
        blocked = self.transfer('11', 't-v1-over')
        self.assertEqual(blocked.status_code, 400)
        self.assertEqual(Decimal(blocked.data['daily_limit']),
                         Decimal('10'))
        self.assertEqual(self.transfer('10', 't-v1-ok').status_code, 200)

    def test_expired_paid_vip_falls_to_vip0_limits(self):
        GoalignAccount.objects.filter(id=self.account_id).update(
            vip_level=2)  # V2: 100/day
        MemberProfile.objects.filter(account_id=self.account_id).update(
            vip_source='activation',
            vip_expires_at=timezone.now() - timedelta(days=1))
        # VIP0 daily is also 100; use monthly: V2 3000 vs VIP0 1000.
        # A 100 transfer passes daily, status must show VIP0 limits.
        self.assertEqual(self.transfer('100', 't-exp').status_code, 200)
        status_res = self.client.get(
            f'/api/vip/status/{self.account_id}')
        self.assertEqual(status_res.data['vip_level'], 0)
        self.assertEqual(status_res.data['monthly_transfer_limit'],
                         '1000')
        self.assertEqual(
            Decimal(status_res.data['transfer_usage']['daily_used']),
            Decimal('100'))

    def test_enforce_raises_with_state(self):
        account = GoalignAccount.objects.get(id=self.account_id)
        with self.assertRaises(TransferLimitExceeded):
            enforce_transfer_limit(account, 'USDT', Decimal('101'))
        self.assertIsNone(
            enforce_transfer_limit(account, 'BTC', Decimal('999')))


class TransferLimitRaceTests(TransactionTestCase):
    """Concurrent transfers serialize on the profile row lock: two
    simultaneous 60 USDT transfers at VIP0, exactly one succeeds."""

    def test_concurrent_transfers_one_wins(self):
        import threading
        cache.clear()
        client = APIClient()
        user = register(client, 'race@example.com')
        account_id = user['user']['id']
        set_balance(account_id, 'USDT', '5000')
        results = []

        def attempt(key):
            c = APIClient()
            c.credentials(
                HTTP_AUTHORIZATION=f"Bearer {user['access']}")
            res = c.post('/api/wallet/transfer', {
                'asset': 'USDT', 'amount': '60',
                'from_account': 'spot', 'to_account': 'futures',
                'idempotency_key': key,
            }, format='json')
            results.append(res.status_code)
            from django.db import connections
            connections.close_all()

        threads = [threading.Thread(target=attempt, args=(f'r-{i}',))
                   for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        self.assertEqual(sorted(results), [200, 400])
        self.assertEqual(
            balance(account_id, account_type='futures'), Decimal('60'))


class ReferralRewardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.referrer_client = APIClient()
        self.referrer = register(
            self.referrer_client, 'referrer@example.com')
        self.referrer_id = self.referrer['user']['id']
        code = MemberProfile.objects.get(
            account_id=self.referrer_id).referral_code
        self.client = APIClient()
        self.user = register(
            self.client, 'referred@example.com', referral_code=code)
        self.account_id = self.user['user']['id']
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.user['access']}")
        set_balance(self.account_id, 'USDT', '1000')
        set_balance(self.referrer_id, 'USDT', '0')
        self.client.post('/api/auth/safe-password', {
            'current_password': PASSWORD, 'safe_password': SAFE,
        }, format='json')

    def upgrade(self, level=1, key='buy-1'):
        return self.client.post('/api/vip/upgrade', {
            'target_level': level, 'safe_password': SAFE,
            'idempotency_key': key,
        }, format='json')

    def test_reward_pays_ten_percent_once(self):
        res = self.upgrade(level=1)  # $50 package, $5 reward
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(balance(self.referrer_id), Decimal('5'))
        reward = ReferralReward.objects.get()
        self.assertEqual(reward.amount_usdt, Decimal('5'))
        self.assertEqual(reward.status, 'paid')
        # Idempotent purchase retry: no second reward.
        retry = self.upgrade(level=1)
        self.assertTrue(retry.data['already_processed'])
        self.assertEqual(balance(self.referrer_id), Decimal('5'))
        self.assertEqual(ReferralReward.objects.count(), 1)
        # Referrer status + history show the real total.
        self.referrer_client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.referrer['access']}")
        status_res = self.referrer_client.get(
            f'/api/vip/status/{self.referrer_id}')
        self.assertEqual(
            Decimal(status_res.data['total_rewards_usdt']), Decimal('5'))
        history = self.referrer_client.get('/api/vip/rewards')
        self.assertEqual(len(history.data['rewards']), 1)
        self.assertEqual(
            Decimal(history.data['rewards'][0]['amount_usdt']),
            Decimal('5'))
        self.assertEqual(history.data['rewards'][0]['status'], 'paid')

    def test_no_referrer_no_reward(self):
        solo_client = APIClient()
        solo = register(solo_client, 'solo@example.com')
        solo_id = solo['user']['id']
        set_balance(solo_id, 'USDT', '1000')
        solo_client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {solo['access']}")
        solo_client.post('/api/auth/safe-password', {
            'current_password': PASSWORD, 'safe_password': SAFE,
        }, format='json')
        res = solo_client.post('/api/vip/upgrade', {
            'target_level': 1, 'safe_password': SAFE,
            'idempotency_key': 'solo-1',
        }, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(ReferralReward.objects.count(), 0)

    def test_self_referral_pays_nothing(self):
        MemberProfile.objects.filter(account_id=self.account_id).update(
            referred_by_id=self.account_id)
        res = self.upgrade(level=1, key='self-1')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(ReferralReward.objects.count(), 0)

    def test_reversal_debits_back_and_is_idempotent(self):
        self.upgrade(level=1)
        activation = VipActivation.objects.get(
            account_id=self.account_id)
        reward = reverse_referral_reward(
            activation, reason='package refunded')
        self.assertEqual(reward.status, 'reversed')
        self.assertEqual(balance(self.referrer_id), Decimal('0'))
        again = reverse_referral_reward(activation, reason='again')
        self.assertEqual(again.status, 'reversed')
        self.assertEqual(balance(self.referrer_id), Decimal('0'))
        self.referrer_client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.referrer['access']}")
        history = self.referrer_client.get('/api/vip/rewards')
        self.assertEqual(
            Decimal(history.data['total_rewards_usdt']), Decimal('0'))
        self.assertEqual(history.data['rewards'][0]['status'],
                         'reversed')
