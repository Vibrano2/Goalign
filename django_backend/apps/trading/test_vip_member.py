"""Mine + Activate VIP tests (2026-12-29): paid V1-V8 activation
from USDT spot, safe password, idempotency, expiry vs admin-granted,
referral code/team."""
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.member import expire_due_vip_activations
from apps.authentication.models import (
    AccountSecurity, GoalignAccount, MemberProfile, VipActivation,
)
from apps.wallets.models import Balance

PASSWORD = 'Str0ng!Passw0rd'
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


def set_usdt(account_id, available):
    Balance.objects.update_or_create(
        user_id=account_id, asset='USDT', account_type='spot',
        defaults={'total': Decimal(available),
                  'available': Decimal(available), 'locked': Decimal('0')})


def usdt(account_id):
    return Balance.objects.get(
        user_id=account_id, asset='USDT', account_type='spot').available


class VipMemberTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'member@example.com')
        self.account_id = self.user['user']['id']
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.user['access']}")
        set_usdt(self.account_id, '1000')

    def set_safe(self, safe=SAFE):
        return self.client.post(
            '/api/auth/safe-password',
            {'current_password': PASSWORD, 'safe_password': safe},
            format='json')

    def upgrade(self, level=1, safe=SAFE, key='key-1'):
        return self.client.post(
            '/api/vip/upgrade',
            {'target_level': level, 'safe_password': safe,
             'idempotency_key': key}, format='json')

    def test_status_has_packages_code_and_balance(self):
        res = self.client.get(f'/api/vip/status/{self.account_id}')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['vip_level'], 0)
        self.assertEqual(len(res.data['packages']), 8)
        self.assertEqual(res.data['packages'][0]['price_usdt'], '50')
        self.assertEqual(res.data['packages'][7]['price_usdt'], '300000')
        self.assertRegex(res.data['referral_code'], r'^M\d{7}$')
        self.assertEqual(Decimal(res.data['usdt_spot_available']),
                         Decimal('1000'))
        self.assertFalse(res.data['has_safe_password'])
        # VIP0 owner defaults 2026-12-31: $100/day, $1,000/month.
        self.assertEqual(res.data['daily_transfer_limit'], '100')
        self.assertEqual(res.data['monthly_transfer_limit'], '1000')

    def test_upgrade_without_safe_password_charges_nothing(self):
        res = self.upgrade()
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.data['code'], 'safe_password_not_set')
        self.assertEqual(usdt(self.account_id), Decimal('1000'))

    def test_safe_password_set_requires_login_password_and_differs(self):
        bad = self.client.post(
            '/api/auth/safe-password',
            {'current_password': 'wrong', 'safe_password': SAFE},
            format='json')
        self.assertEqual(bad.status_code, 403)
        same = self.set_safe(safe=PASSWORD)
        self.assertEqual(same.status_code, 400)
        ok = self.set_safe()
        self.assertEqual(ok.status_code, 200)
        profile = MemberProfile.objects.get(account_id=self.account_id)
        self.assertNotIn(SAFE, profile.safe_password_hash)

    def test_upgrade_success_debits_once_and_sets_expiry(self):
        self.set_safe()
        res = self.upgrade(level=1)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['vip_level'], 1)
        self.assertEqual(usdt(self.account_id), Decimal('950'))
        account = GoalignAccount.objects.get(id=self.account_id)
        self.assertEqual(account.vip_level, 1)
        activation = VipActivation.objects.get(account_id=self.account_id)
        self.assertEqual(activation.price_usdt, Decimal('50'))
        self.assertEqual(activation.validity_days, 60)
        self.assertGreater(activation.expires_at,
                           timezone.now() + timedelta(days=59))
        # Idempotent retry: no second debit, no second record.
        retry = self.upgrade(level=1)
        self.assertEqual(retry.status_code, 200)
        self.assertTrue(retry.data['already_processed'])
        self.assertEqual(usdt(self.account_id), Decimal('950'))
        self.assertEqual(
            VipActivation.objects.filter(
                account_id=self.account_id).count(), 1)
        # Records endpoint lists it.
        records = self.client.get('/api/vip/records')
        self.assertEqual(len(records.data['records']), 1)
        self.assertEqual(records.data['records'][0]['status'], 'active')

    def test_wrong_safe_password_and_insufficient_balance_no_charge(self):
        self.set_safe()
        wrong = self.upgrade(safe='nope-nope', key='k-wrong')
        self.assertEqual(wrong.status_code, 403)
        self.assertEqual(usdt(self.account_id), Decimal('1000'))
        poor = self.upgrade(level=3, key='k-poor')  # $3000 > $1000
        self.assertEqual(poor.status_code, 400)
        self.assertEqual(poor.data['code'], 'insufficient_usdt')
        self.assertEqual(usdt(self.account_id), Decimal('1000'))
        self.assertEqual(VipActivation.objects.count(), 0)

    def test_lower_tier_blocked_while_active(self):
        self.set_safe()
        set_usdt(self.account_id, '10000')
        self.assertEqual(self.upgrade(level=2, key='k2').status_code, 200)
        lower = self.upgrade(level=1, key='k1')
        self.assertEqual(lower.status_code, 400)
        self.assertEqual(usdt(self.account_id), Decimal('9500'))

    def test_expiry_downgrades_paid_but_not_admin_granted(self):
        self.set_safe()
        self.assertEqual(self.upgrade(level=1).status_code, 200)
        profile = MemberProfile.objects.get(account_id=self.account_id)
        profile.vip_expires_at = timezone.now() - timedelta(days=1)
        profile.save(update_fields=['vip_expires_at'])
        VipActivation.objects.filter(account_id=self.account_id).update(
            expires_at=timezone.now() - timedelta(days=1))
        res = self.client.get(f'/api/vip/status/{self.account_id}')
        self.assertEqual(res.data['vip_level'], 0)
        self.assertEqual(
            VipActivation.objects.get(
                account_id=self.account_id).status, 'expired')
        # Admin-granted: level with no activation expiry survives.
        account = GoalignAccount.objects.get(id=self.account_id)
        account.vip_level = 4
        account.save(update_fields=['vip_level'])
        self.assertEqual(expire_due_vip_activations(), 0)
        res = self.client.get(f'/api/vip/status/{self.account_id}')
        self.assertEqual(res.data['vip_level'], 4)
        self.assertEqual(res.data['vip_source'], 'admin')

    def test_referral_register_link_and_team(self):
        code = self.user['user']['referral_code']
        self.assertRegex(code, r'^M\d{7}$')
        other = APIClient()
        bad = other.post(
            '/api/auth/register',
            {'email': 'bad@example.com', 'password': PASSWORD,
             'referral_code': 'M0000000'}, format='json')
        self.assertEqual(bad.status_code, 400)
        register(other, 'friend@example.com', referral_code=code.lower())
        team = self.client.get('/api/vip/team')
        self.assertEqual(team.status_code, 200)
        self.assertEqual(len(team.data['team']), 1)
        self.assertEqual(team.data['team'][0]['email_masked'],
                         'fr***@example.com')
        self.assertEqual(team.data['team'][0]['vip_level'], 0)

    def test_safe_password_lockout(self):
        self.set_safe()
        for i in range(5):
            res = self.upgrade(safe='wrong-one', key=f'lock-{i}')
            self.assertEqual(res.status_code, 403)
        locked = self.upgrade(key='lock-final')
        self.assertEqual(locked.status_code, 403)
        self.assertEqual(locked.data['code'], 'safe_password_locked')
        self.assertEqual(usdt(self.account_id), Decimal('1000'))
