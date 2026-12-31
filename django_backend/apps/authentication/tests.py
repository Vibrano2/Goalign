import re
import time
from unittest.mock import patch
from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient, APIRequestFactory

from apps.authentication.models import (
    AccountSecurity, GoalignAccount, GoalignProfile,
)
from apps.authentication.test_helpers import enrol_totp, totp_code
from apps.authentication.verification import _totp_at
from apps.authentication.permissions import IsFinanceOperator, IsSuperAdmin

STRONG_PASSWORD = 'Str0ng!Passw0rd#42'


def register(client, email, password=STRONG_PASSWORD, **extra):
    return client.post(
        '/api/auth/register',
        {'email': email, 'password': password, **extra},
        format='json',
    )


def mark_verified(email):
    AccountSecurity.objects.update_or_create(
        account=GoalignAccount.objects.get(email=email),
        defaults={'email_verified': True})


class RbacPermissionTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.finance_group = Group.objects.create(name='FINANCE_OPERATOR')
        self.superadmin_group = Group.objects.create(name='SUPERADMIN')

    def test_rbac_finance_operator(self):
        user = User.objects.create(username='testuser')
        request = self.factory.get('/api/test/')
        request.user = user

        perm = IsFinanceOperator()
        self.assertFalse(perm.has_permission(request, None))

        user.groups.add(self.finance_group)
        self.assertTrue(perm.has_permission(request, None))

    def test_superadmin_policy(self):
        # Native Django superuser without the Goalign SUPERADMIN group
        # must NOT be a Goalign SuperAdmin.
        user = User.objects.create(
            username='superuser_django', is_superuser=True, is_staff=True
        )
        request = self.factory.get('/api/test/')
        request.user = user

        perm = IsSuperAdmin()
        self.assertFalse(perm.has_permission(request, None))

        user.groups.add(self.superadmin_group)
        self.assertTrue(perm.has_permission(request, None))


class JwtAuthEndpointTests(TestCase):
    def setUp(self):
        cache.clear()  # reset auth throttling between tests
        self.client = APIClient()

    def test_register_creates_account_profile_and_tokens(self):
        response = register(
            self.client, 'New@Example.com', display_name='New Trader'
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertEqual(response.data['user']['email'], 'new@example.com')
        self.assertEqual(response.data['user']['display_name'], 'New Trader')
        self.assertIsNone(response.data['user']['legacy_uid'])

        user = User.objects.get(email='new@example.com')
        account = GoalignAccount.objects.get(email='new@example.com')
        profile = GoalignProfile.objects.get(user=user)
        self.assertEqual(profile.account_id, account.id)
        self.assertTrue(user.check_password(STRONG_PASSWORD))

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {response.data['access']}"
        )
        me = self.client.get('/api/auth/me')
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data['id'], account.id)

    def test_register_duplicate_email_rejected_case_insensitively(self):
        self.assertEqual(register(self.client, 'dup@example.com').status_code, 201)
        response = register(self.client, 'DUP@example.com')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            GoalignAccount.objects.filter(email__iexact='dup@example.com').count(),
            1,
        )

    def test_register_weak_password_rejected(self):
        response = register(self.client, 'weak@example.com', password='password')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(email='weak@example.com').exists())

    def test_register_invalid_email_rejected(self):
        response = register(self.client, 'not-an-email')
        self.assertEqual(response.status_code, 400)

    def test_login_success(self):
        register(self.client, 'login@example.com')
        response = self.client.post(
            '/api/auth/login',
            {'email': 'LOGIN@example.com', 'password': STRONG_PASSWORD},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertEqual(response.data['user']['email'], 'login@example.com')

    def test_login_failure_is_generic(self):
        register(self.client, 'known@example.com')
        wrong_password = self.client.post(
            '/api/auth/login',
            {'email': 'known@example.com', 'password': 'Wr0ng!Passw0rd#42'},
            format='json',
        )
        unknown_email = self.client.post(
            '/api/auth/login',
            {'email': 'unknown@example.com', 'password': STRONG_PASSWORD},
            format='json',
        )
        self.assertEqual(wrong_password.status_code, 401)
        self.assertEqual(unknown_email.status_code, 401)
        self.assertEqual(wrong_password.data, unknown_email.data)

    def test_me_requires_auth(self):
        self.client.credentials()
        response = self.client.get('/api/auth/me')
        self.assertIn(response.status_code, (401, 403))

    def test_refresh_rotates_and_blacklists_old_token(self):
        tokens = register(self.client, 'rotate@example.com').data
        response = self.client.post(
            '/api/auth/refresh', {'refresh': tokens['refresh']}, format='json'
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertNotEqual(response.data['refresh'], tokens['refresh'])

        reuse = self.client.post(
            '/api/auth/refresh', {'refresh': tokens['refresh']}, format='json'
        )
        self.assertEqual(reuse.status_code, 401)

    def test_logout_blacklists_refresh_token(self):
        tokens = register(self.client, 'logout@example.com').data
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        response = self.client.post(
            '/api/auth/logout', {'refresh': tokens['refresh']}, format='json'
        )
        self.assertEqual(response.status_code, 200, response.data)

        reuse = self.client.post(
            '/api/auth/refresh', {'refresh': tokens['refresh']}, format='json'
        )
        self.assertEqual(reuse.status_code, 401)

    def test_logout_requires_auth(self):
        tokens = register(self.client, 'logout2@example.com').data
        self.client.credentials()
        response = self.client.post(
            '/api/auth/logout', {'refresh': tokens['refresh']}, format='json'
        )
        self.assertIn(response.status_code, (401, 403))

    def test_sync_endpoint_gone(self):
        response = self.client.post('/api/auth/sync', {}, format='json')
        self.assertEqual(response.status_code, 410)

    def test_disabled_user_cannot_use_token(self):
        tokens = register(self.client, 'disabled@example.com').data
        User.objects.filter(email='disabled@example.com').update(is_active=False)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        response = self.client.get('/api/auth/me')
        self.assertIn(response.status_code, (401, 403))


class ApiAuthorizationTests(TestCase):
    """Regression tests: identity comes from the verified JWT only."""

    def setUp(self):
        cache.clear()  # reset auth throttling between tests
        self.client = APIClient()
        self.tokens = {}
        self.accounts = {}
        for name in ('a', 'b', 'admin'):
            response = register(self.client, f'{name}@example.com')
            self.assertEqual(response.status_code, 201, response.data)
            self.tokens[name] = response.data['access']
            self.accounts[name] = response.data['user']['id']
        mark_verified('admin@example.com')
        mark_verified('b@example.com')

    def auth(self, name):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.tokens[name]}"
        )

    def test_unauthenticated_requests_rejected(self):
        self.client.credentials()
        for method, url in [
            ('get', '/api/auth/me'),
            ('get', f"/api/wallet/balances/{self.accounts['a']}"),
            ('post', '/api/wallet/withdraw'),
            ('post', '/api/trade/order'),
            ('get', '/api/admin/users'),
            ('post', f"/api/admin/user/{self.accounts['a']}/fund"),
        ]:
            response = getattr(self.client, method)(url, {}, format='json')
            self.assertIn(response.status_code, (401, 403), url)

    def test_forged_token_rejected(self):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer forged-token')
        response = self.client.get('/api/auth/me')
        self.assertIn(response.status_code, (401, 403))

    def test_me_returns_only_own_account(self):
        self.auth('a')
        response = self.client.get(
            f"/api/auth/me?userId={self.accounts['b']}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['id'], self.accounts['a'])
        self.assertEqual(response.data['email'], 'a@example.com')

    def test_cannot_access_other_users_balances(self):
        self.auth('a')
        response = self.client.get(f"/api/wallet/balances/{self.accounts['b']}")
        self.assertEqual(response.status_code, 403)
        response = self.client.get(f"/api/wallet/balances/{self.accounts['a']}")
        self.assertEqual(response.status_code, 200)

    def test_admin_endpoints_require_admin(self):
        self.auth('a')
        self.assertEqual(self.client.get('/api/admin/users').status_code, 403)
        self.assertEqual(
            self.client.post(
                f"/api/admin/user/{self.accounts['a']}/fund",
                {'amount': '1000'},
                format='json',
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/api/admin/user/{self.accounts['a']}/kyc",
                {'kyc_status': 'verified'},
                format='json',
            ).status_code,
            403,
        )

    def test_admin_account_can_list_users(self):
        GoalignAccount.objects.filter(id=self.accounts['admin']).update(
            is_admin=True
        )
        enrol_totp(self.accounts['admin'])
        mark_verified('admin@example.com')
        mark_verified('b@example.com')
        self.auth('admin')
        response = self.client.get('/api/admin/users')
        self.assertEqual(response.status_code, 200)

    def test_mock_deposit_disabled_outside_mock_mode(self):
        self.auth('a')
        with override_settings(ENABLE_MOCK_FINANCE=False):
            response = self.client.post(
                '/api/wallet/deposit',
                {'asset': 'USDT', 'amount': '1000000'},
                format='json',
            )
        self.assertEqual(response.status_code, 403)

    def test_mock_deposit_cannot_credit_another_user(self):
        self.auth('a')
        with override_settings(ENABLE_MOCK_FINANCE=True):
            response = self.client.post(
                '/api/wallet/deposit',
                {
                    'user_id': str(self.accounts['b']),
                    'asset': 'USDT',
                    'amount': '1000',
                },
                format='json',
            )
        self.assertEqual(response.status_code, 403)


class AdminDashboardApiTests(TestCase):
    """Admin dashboard endpoints: stats, search/pagination, field keys."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.tokens = {}
        self.accounts = {}
        for name in ('a', 'b', 'admin'):
            response = register(self.client, f'{name}@example.com')
            self.assertEqual(response.status_code, 201, response.data)
            self.tokens[name] = response.data['access']
            self.accounts[name] = response.data['user']['id']
        GoalignAccount.objects.filter(id=self.accounts['admin']).update(
            is_admin=True
        )
        enrol_totp(self.accounts['admin'])
        mark_verified('admin@example.com')
        mark_verified('b@example.com')
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.tokens['admin']}"
        )

    def test_group_admin_me_reports_effective_is_admin(self):
        # ADMIN-group member whose account flag is false must still see
        # is_admin=true in /me (frontend route guard) and pass the API.
        group, _ = Group.objects.get_or_create(name='ADMIN')
        user = User.objects.get(email='b@example.com')
        user.groups.add(group)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.tokens['b']}"
        )
        response = self.client.get('/api/auth/me')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['is_admin'])
        self.assertEqual(self.client.get('/api/admin/users').status_code, 200)
        # Non-admin stays false.
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.tokens['a']}"
        )
        self.assertFalse(self.client.get('/api/auth/me').data['is_admin'])

    def test_admin_stats(self):
        GoalignAccount.objects.filter(id=self.accounts['a']).update(
            kyc_status='pending'
        )
        response = self.client.get('/api/admin/stats')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['total_users'], 3)
        self.assertEqual(response.data['pending_kyc'], 1)
        self.assertEqual(response.data['pending_withdrawals'], 0)

    def test_admin_users_search_filter_pagination(self):
        GoalignAccount.objects.filter(id=self.accounts['a']).update(
            kyc_status='pending'
        )
        response = self.client.get('/api/admin/users?search=a@example')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['users'][0]['email'], 'a@example.com')
        self.assertIn('balances', response.data['users'][0])

        response = self.client.get('/api/admin/users?kyc_status=pending')
        self.assertEqual(response.data['count'], 1)

        response = self.client.get('/api/admin/users?page=2&page_size=2')
        self.assertEqual(response.data['count'], 3)
        self.assertEqual(response.data['pages'], 2)
        self.assertEqual(len(response.data['users']), 1)

        response = self.client.get('/api/admin/users?kyc_status=bogus')
        self.assertEqual(response.status_code, 400)

    def test_admin_vip_and_kyc_accept_frontend_keys(self):
        target = self.accounts['a']
        response = self.client.post(
            f'/api/admin/user/{target}/vip', {'level': 3, 'totp_code': totp_code()}, format='json'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            GoalignAccount.objects.get(id=target).vip_level, 3
        )
        # Reject must reject (previously defaulted to 'verified').
        response = self.client.post(
            f'/api/admin/user/{target}/kyc', {'status': 'rejected', 'totp_code': totp_code()},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            GoalignAccount.objects.get(id=target).kyc_status, 'rejected'
        )
        # Missing status is an error, never a silent approval.
        response = self.client.post(
            f'/api/admin/user/{target}/kyc', {'totp_code': totp_code()}, format='json'
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            GoalignAccount.objects.get(id=target).kyc_status, 'rejected'
        )

    def test_admin_fund_rejects_unsupported_asset(self):
        response = self.client.post(
            f"/api/admin/user/{self.accounts['a']}/fund",
            {'asset': 'DOGE', 'amount': '10', 'totp_code': totp_code()},
            format='json',
        )
        self.assertEqual(response.status_code, 400)

    def test_admin_withdrawals_filter_owner_and_txid(self):
        from decimal import Decimal
        from apps.wallets.models import WithdrawalRequest

        wd = WithdrawalRequest.objects.create(
            user_id=self.accounts['a'],
            asset='USDT',
            amount=Decimal('50'),
            address='TExampleAddress',
            network='TRC20',
            status='pending',
            idempotency_key='admin-test-wd-1',
        )
        response = self.client.get('/api/admin/withdrawals?status=pending')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(
            response.data['withdrawals'][0]['email'], 'a@example.com'
        )
        response = self.client.get('/api/admin/withdrawals?status=rejected')
        self.assertEqual(response.data['count'], 0)

        # Approve without a txid is refused (no fabricated txids).
        response = self.client.post(
            f'/api/admin/withdrawals/{wd.withdrawal_uuid}/approve',
            {'totp_code': totp_code()}, format='json',
        )
        self.assertEqual(response.status_code, 400)
        wd.refresh_from_db()
        self.assertEqual(wd.status, 'pending')
        response = self.client.post(
            f'/api/admin/withdrawals/{wd.withdrawal_uuid}/approve',
            {'provider_txid': 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 'totp_code': totp_code()}, format='json',
        )
        self.assertEqual(response.status_code, 200)
        wd.refresh_from_db()
        self.assertEqual(wd.status, 'completed')
        self.assertEqual(wd.provider_txid, 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')
        # Second action conflicts with a clear message.
        response = self.client.post(
            f'/api/admin/withdrawals/{wd.withdrawal_uuid}/reject',
            {'totp_code': totp_code()}, format='json',
        )
        self.assertEqual(response.status_code, 409)


class AuthHardeningTests(TestCase):
    """Audit v2 C1/H1/H2/H3/H8/M5/M6 regression tests."""

    NEW_PASSWORD = 'N3w!Str0ng#Passw0rd99'

    def setUp(self):
        cache.clear()
        mail.outbox = []
        self.client = APIClient()

    # ------------------------------------------------------------ helpers
    def _code_from_mail(self):
        self.assertTrue(mail.outbox, 'expected an OTP email')
        match = re.search(r'code is: (\d{6})', mail.outbox[-1].body)
        self.assertIsNotNone(match, mail.outbox[-1].body)
        return match.group(1)

    def _forgot(self, email):
        response = self.client.post(
            '/api/auth/password/forgot', {'email': email}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn('dev_otp', response.data)
        return response

    def _reset(self, email, code, password=None, **extra):
        return self.client.post(
            '/api/auth/password/reset',
            {'email': email, 'code': code,
             'new_password': password or self.NEW_PASSWORD, **extra},
            format='json')

    def _login(self, email, password=STRONG_PASSWORD, **extra):
        return self.client.post(
            '/api/auth/login',
            {'email': email, 'password': password, **extra},
            format='json')

    def _auth(self, tokens):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

    def _totp_now(self, secret):
        return _totp_at(secret, int(time.time() // 30))

    def _wrong_totp(self, secret):
        valid = {_totp_at(secret, int(time.time() // 30) + d)
                 for d in (-1, 0, 1)}
        for candidate in ('000000', '111111', '222222', '333333'):
            if candidate not in valid:
                return candidate
        raise AssertionError('unreachable')

    def _wrong_otp(self, code):
        return '000000' if code != '000000' else '111111'

    def _enable_2fa(self, tokens):
        self._auth(tokens)
        setup = self.client.post(
            '/api/auth/2fa/setup', {'password': STRONG_PASSWORD},
            format='json')
        self.assertEqual(setup.status_code, 200, setup.data)
        secret = setup.data['secret']
        enable = self.client.post(
            '/api/auth/2fa/enable',
            {'password': STRONG_PASSWORD, 'code': self._totp_now(secret)},
            format='json')
        self.assertEqual(enable.status_code, 200, enable.data)
        self.assertTrue(enable.data['security']['totp_enabled'])
        return secret

    def _backdate_cooldowns(self, email):
        past = timezone.now() - timedelta(minutes=2)
        AccountSecurity.objects.filter(account__email=email).update(
            email_verify_otp_last_sent_at=past,
            password_reset_otp_last_sent_at=past)

    # --------------------------------------------------------------- tests
    def test_reset_brute_force_lockout_invalidates_code(self):
        register(self.client, 'brute@example.com')
        self._forgot('brute@example.com')
        code = self._code_from_mail()
        # Hashed at rest, never the plaintext code.
        sec = AccountSecurity.objects.get(account__email='brute@example.com')
        self.assertEqual(len(sec.password_reset_otp_hash), 64)
        self.assertNotEqual(sec.password_reset_otp_hash, code)
        for _ in range(5):
            response = self._reset(
                'brute@example.com', self._wrong_otp(code))
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data,
                             {'error': 'Invalid email or reset code.'})
        # Even the correct code is dead now (per-account lockout, not
        # just the per-IP throttle: clear the throttle cache first).
        cache.clear()
        response = self._reset('brute@example.com', code)
        self.assertEqual(response.status_code, 400)
        # Password unchanged.
        self.assertEqual(
            self._login('brute@example.com').status_code, 200)

    def test_send_otp_delivery_failure_surfaces_and_allows_retry(self):
        tokens = register(self.client, 'mailfail@example.com').data
        self._auth(tokens)
        self._backdate_cooldowns('mailfail@example.com')
        with patch('apps.authentication.verification.EmailMultiAlternatives.send',
                   side_effect=OSError('smtp down')):
            response = self.client.post(
                '/api/auth/email/send-otp', {}, format='json')
        self.assertEqual(response.status_code, 502, response.data)
        # No cooldown lockout for a code that never arrived: retry works.
        response = self.client.post(
            '/api/auth/email/send-otp', {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(mail.outbox)

    def test_otp_email_html_logo_and_text_fallback(self):
        register(self.client, 'htmlemail@example.com')
        msg = mail.outbox[-1]
        code = self._code_from_mail()
        self.assertIn(code, msg.body)
        self.assertEqual(msg.subject, 'Goalign Email Verification Code')
        html_parts = [c for c, m in msg.alternatives if m == 'text/html']
        self.assertEqual(len(html_parts), 1)
        html = html_parts[0]
        self.assertIn('https://goaling.us/logo.png', html)
        self.assertIn('alt="Goalign"', html)
        self.assertIn(code, html)
        self.assertIn('10 minutes', html)
        self.assertIn('never share this code', html)
        self.assertIn('#03045E', html)
        self.assertIn('#00B4D8', html)
        # Password-reset email is branded the same way.
        self._forgot('htmlemail@example.com')
        reset = mail.outbox[-1]
        self.assertEqual(reset.subject, 'Goalign Password Reset Code')
        reset_html = [c for c, m in reset.alternatives
                      if m == 'text/html'][0]
        self.assertIn('https://goaling.us/logo.png', reset_html)
        self.assertIn(self._code_from_mail(), reset_html)
        self.assertIn(self._code_from_mail(), reset.body)

    def test_otp_purpose_separation(self):
        tokens = register(self.client, 'purpose@example.com').data
        self._auth(tokens)
        self._backdate_cooldowns('purpose@example.com')
        sent = self.client.post('/api/auth/email/send-otp', {}, format='json')
        self.assertEqual(sent.status_code, 200, sent.data)
        self.assertNotIn('dev_otp', sent.data)
        verify_code = self._code_from_mail()
        self._forgot('purpose@example.com')
        reset_code = self._code_from_mail()
        while verify_code == reset_code:  # 1-in-10^6 coincidence guard
            self._backdate_cooldowns('purpose@example.com')
            self.client.post('/api/auth/email/send-otp', {}, format='json')
            verify_code = self._code_from_mail()
        # A verify code is not a reset code, and vice versa.
        self.assertEqual(
            self._reset('purpose@example.com', verify_code).status_code, 400)
        self._auth(tokens)
        response = self.client.post(
            '/api/auth/email/verify-otp', {'code': reset_code},
            format='json')
        self.assertEqual(response.status_code, 400)
        # Each still works for its own purpose.
        response = self.client.post(
            '/api/auth/email/verify-otp', {'code': verify_code},
            format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            self._reset('purpose@example.com', reset_code).status_code, 200)

    def test_reset_code_single_use_and_revokes_refresh_and_notifies(self):
        tokens = register(self.client, 'single@example.com').data
        self._forgot('single@example.com')
        code = self._code_from_mail()
        with self.captureOnCommitCallbacks(execute=True):
            response = self._reset('single@example.com', code)
        self.assertEqual(response.status_code, 200)
        # Notification email sent.
        self.assertTrue(any('password was changed' in m.subject
                            for m in mail.outbox))
        # Code cannot be replayed.
        cache.clear()
        self.assertEqual(
            self._reset('single@example.com', code).status_code, 400)
        # Pre-reset refresh token is revoked.
        reuse = self.client.post(
            '/api/auth/refresh', {'refresh': tokens['refresh']},
            format='json')
        self.assertEqual(reuse.status_code, 401)
        # Old password dead, new password works.
        self.assertEqual(self._login('single@example.com').status_code, 401)
        self.assertEqual(
            self._login('single@example.com',
                        password=self.NEW_PASSWORD).status_code, 200)

    def test_forgot_and_reset_do_not_enumerate(self):
        register(self.client, 'known2@example.com')
        known = self._forgot('known2@example.com')
        unknown = self._forgot('ghost@example.com')
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known.data, unknown.data)
        wrong_code = self._reset('known2@example.com', '000000')
        unknown_reset = self._reset('ghost@example.com', '000000')
        self.assertEqual(wrong_code.status_code, unknown_reset.status_code)
        self.assertEqual(wrong_code.data, unknown_reset.data)

    def test_reset_enforces_password_validators_without_consuming_code(self):
        register(self.client, 'validators@example.com')
        self._forgot('validators@example.com')
        code = self._code_from_mail()
        weak = self._reset('validators@example.com', code,
                           password='12345678')
        self.assertEqual(weak.status_code, 400)
        # Same code still works with a valid password.
        self.assertEqual(
            self._reset('validators@example.com', code).status_code, 200)

    def test_reset_requires_totp_when_2fa_enabled(self):
        tokens = register(self.client, 'reset2fa@example.com').data
        secret = self._enable_2fa(tokens)
        self.client.credentials()
        self._forgot('reset2fa@example.com')
        code = self._code_from_mail()
        no_totp = self._reset('reset2fa@example.com', code)
        self.assertEqual(no_totp.status_code, 400)
        self.assertTrue(no_totp.data.get('totp_required'))
        wrong_totp = self._reset(
            'reset2fa@example.com', code,
            totp_code=self._wrong_totp(secret))
        self.assertEqual(wrong_totp.status_code, 400)
        # Reset code was not consumed by the TOTP failures.
        ok = self._reset('reset2fa@example.com', code,
                         totp_code=self._totp_now(secret))
        self.assertEqual(ok.status_code, 200, ok.data)

    def test_legacy_account_without_django_user_can_reset_and_login(self):
        GoalignAccount.objects.create(
            email='legacy@example.com', display_name='Legacy',
            legacy_uid='legacy-uid-1')
        self._forgot('legacy@example.com')
        code = self._code_from_mail()
        self.assertEqual(
            self._reset('legacy@example.com', code).status_code, 200)
        login = self._login('legacy@example.com',
                            password=self.NEW_PASSWORD)
        self.assertEqual(login.status_code, 200, login.data)
        self.assertIn('access', login.data)
        profile = GoalignProfile.objects.get(
            account__email='legacy@example.com')
        self.assertEqual(profile.user.email, 'legacy@example.com')

    def test_login_requires_totp_when_2fa_enabled(self):
        tokens = register(self.client, 'login2fa@example.com').data
        secret = self._enable_2fa(tokens)
        self.client.credentials()
        no_code = self._login('login2fa@example.com')
        self.assertEqual(no_code.status_code, 401)
        self.assertTrue(no_code.data.get('totp_required'))
        self.assertNotIn('access', no_code.data)
        wrong = self._login('login2fa@example.com',
                            totp_code=self._wrong_totp(secret))
        self.assertEqual(wrong.status_code, 401)
        self.assertNotIn('access', wrong.data)
        ok = self._login('login2fa@example.com',
                         totp_code=self._totp_now(secret))
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertIn('access', ok.data)

    def test_2fa_setup_requires_password_and_never_rediscloses_secret(self):
        tokens = register(self.client, 'setup2fa@example.com').data
        self._auth(tokens)
        # No password -> no setup.
        response = self.client.post('/api/auth/2fa/setup', {}, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('secret', response.data)
        secret = self._enable_2fa(tokens)
        # Enabled: password alone must not re-disclose the secret.
        response = self.client.post(
            '/api/auth/2fa/setup', {'password': STRONG_PASSWORD},
            format='json')
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('secret', response.data)
        # Password + current code starts a re-setup with a NEW secret;
        # the old authenticator keeps working until enable succeeds.
        response = self.client.post(
            '/api/auth/2fa/setup',
            {'password': STRONG_PASSWORD, 'code': self._totp_now(secret)},
            format='json')
        self.assertEqual(response.status_code, 200, response.data)
        new_secret = response.data['secret']
        self.assertNotEqual(new_secret, secret)
        self.client.credentials()
        self.assertEqual(
            self._login('setup2fa@example.com',
                        totp_code=self._totp_now(secret)).status_code, 200)
        # Enable the new secret, then only it works at login.
        self._auth(tokens)
        enable = self.client.post(
            '/api/auth/2fa/enable',
            {'password': STRONG_PASSWORD,
             'code': self._totp_now(new_secret)},
            format='json')
        self.assertEqual(enable.status_code, 200, enable.data)
        self.client.credentials()
        cache.clear()
        self.assertEqual(
            self._login('setup2fa@example.com',
                        totp_code=self._totp_now(new_secret)).status_code,
            200)

    def test_2fa_disable_requires_password_and_code(self):
        tokens = register(self.client, 'disable2fa@example.com').data
        secret = self._enable_2fa(tokens)
        self._auth(tokens)
        # Code without password.
        response = self.client.post(
            '/api/auth/2fa/disable', {'code': self._totp_now(secret)},
            format='json')
        self.assertEqual(response.status_code, 403)
        # Password with wrong code.
        response = self.client.post(
            '/api/auth/2fa/disable',
            {'password': STRONG_PASSWORD,
             'code': self._wrong_totp(secret)},
            format='json')
        self.assertEqual(response.status_code, 400)
        # Both correct.
        response = self.client.post(
            '/api/auth/2fa/disable',
            {'password': STRONG_PASSWORD, 'code': self._totp_now(secret)},
            format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['security']['totp_enabled'])
        self.client.credentials()
        self.assertEqual(
            self._login('disable2fa@example.com').status_code, 200)

    def test_withdrawal_gated_on_email_verification_and_totp(self):
        from decimal import Decimal
        from apps.wallets.models import Balance

        tokens = register(self.client, 'withdraw@example.com').data
        account_id = tokens['user']['id']
        Balance.objects.update_or_create(
            user_id=account_id, asset='USDT', account_type='spot',
            defaults={'total': Decimal('100'),
                      'available': Decimal('100'),
                      'locked': Decimal('0')})
        self._auth(tokens)
        body = {'asset': 'USDT', 'amount': '10', 'address': 'TA4Y62o6YC2Zsck9rZVGTvqW1AQ7X9zTnj',
                'network': 'TRC20', 'idempotencyKey': 'wd-gate-1'}
        # Unverified email -> blocked with a clear code.
        response = self.client.post('/api/wallet/withdraw', body,
                                    format='json')
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(response.data.get('code'),
                         'email_verification_required')
        # Verify email, enable 2FA.
        self.client.post('/api/auth/email/send-otp', {}, format='json')
        verify = self.client.post(
            '/api/auth/email/verify-otp',
            {'code': self._code_from_mail()}, format='json')
        self.assertEqual(verify.status_code, 200, verify.data)
        secret = self._enable_2fa(tokens)
        self._auth(tokens)
        # Verified but no TOTP -> blocked.
        response = self.client.post('/api/wallet/withdraw', body,
                                    format='json')
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(response.data.get('code'), 'totp_required')
        # With TOTP -> accepted.
        response = self.client.post(
            '/api/wallet/withdraw',
            {**body, 'totp_code': self._totp_now(secret)}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

    def test_deposit_address_change_requires_totp_when_enabled(self):
        tokens = register(self.client, 'admin2fa@example.com').data
        GoalignAccount.objects.filter(
            id=tokens['user']['id']).update(is_admin=True)
        mark_verified('admin2fa@example.com')
        secret = self._enable_2fa(tokens)
        self._auth(tokens)
        body = {'asset': 'USDT', 'network': 'TRC20',
                'address': 'TA4Y62o6YC2Zsck9rZVGTvqW1AQ7X9zTnj',
                'confirm_address': 'TA4Y62o6YC2Zsck9rZVGTvqW1AQ7X9zTnj'}
        response = self.client.post('/api/admin/deposit-addresses', body,
                                    format='json')
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(response.data.get('code'), 'totp_required')
        response = self.client.post(
            '/api/admin/deposit-addresses',
            {**body, 'totp_code': self._totp_now(secret)}, format='json')
        self.assertIn(response.status_code, (200, 201), response.data)

    def test_change_password_revokes_refresh_and_issues_new_pair(self):
        tokens = register(self.client, 'change@example.com').data
        self._auth(tokens)
        wrong = self.client.post(
            '/api/auth/password/change',
            {'current_password': 'Wr0ng!Passw0rd#42',
             'new_password': self.NEW_PASSWORD},
            format='json')
        self.assertEqual(wrong.status_code, 403)
        ok = self.client.post(
            '/api/auth/password/change',
            {'current_password': STRONG_PASSWORD,
             'new_password': self.NEW_PASSWORD},
            format='json')
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertIn('access', ok.data)
        reuse = self.client.post(
            '/api/auth/refresh', {'refresh': tokens['refresh']},
            format='json')
        self.assertEqual(reuse.status_code, 401)

    def test_forgot_is_ip_throttled(self):
        register(self.client, 'throttle@example.com')
        cache.clear()
        statuses = [
            self.client.post('/api/auth/password/forgot',
                             {'email': 'throttle@example.com'},
                             format='json').status_code
            for _ in range(12)
        ]
        self.assertIn(429, statuses)


class SessionLifetimeConfigTests(SimpleTestCase):
    """Owner directive: users stay logged in. Refresh lifetime is
    30 days sliding (rotation re-issues on every refresh), with
    rotation + blacklist unchanged so logout still revokes."""

    def test_refresh_lifetime_is_30_days_with_rotation(self):
        self.assertEqual(
            settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'],
            timedelta(days=30),
        )
        self.assertTrue(settings.SIMPLE_JWT['ROTATE_REFRESH_TOKENS'])
        self.assertTrue(settings.SIMPLE_JWT['BLACKLIST_AFTER_ROTATION'])


class RefreshThrottleTests(TestCase):
    """Session restore refreshes on every page load, so refresh must
    not share the 10/min credential throttle (page-test retest:
    active users were logged out by 429s)."""

    def test_repeated_refreshes_not_throttled_at_credential_rate(self):
        client = APIClient()
        response = register(client, 'refresh-throttle@example.com')
        self.assertEqual(response.status_code, 201, response.data)
        cache.clear()
        refresh = response.data['refresh']
        for _ in range(15):
            response = client.post(
                '/api/auth/refresh', {'refresh': refresh}, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            refresh = response.data['refresh']


class MandatoryEmailOtpTests(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []
        self.client = APIClient()

    def _code_from_mail(self):
        self.assertTrue(mail.outbox)
        m = re.search(r'(\d{6})', mail.outbox[-1].body)
        self.assertIsNotNone(m)
        return m.group(1)

    def test_register_sends_otp_and_unverified_blocked(self):
        r = register(self.client, 'gate@example.com')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertFalse(r.data['user']['email_verified'])
        self.assertTrue(r.data['verification_email_sent'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['gate@example.com'])
        code = self._code_from_mail()
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
        # Read-only allowed
        self.assertEqual(self.client.get('/api/auth/me').status_code, 200)
        self.assertFalse(
            self.client.get('/api/auth/me').data['email_verified'])
        # Money actions blocked
        for path, body in [
            ('/api/wallet/deposit/manual',
             {'asset': 'BTC', 'network': 'BTC', 'amount': '0.1'}),
            ('/api/wallet/withdraw',
             {'asset': 'USDT', 'amount': '10', 'network': 'TRC20',
              'address': 'TA4Y62o6YC2Zsck9rZVGTvqW1AQ7X9zTnj'}),
            ('/api/trade/order',
             {'symbol': 'BTCUSDT', 'side': 'buy', 'type': 'market',
              'amount': '0.001'}),
            ('/api/kyc/request', {}),
        ]:
            resp = self.client.post(path, body, format='json')
            self.assertEqual(resp.status_code, 403, (path, resp.data))
            self.assertEqual(
                resp.data.get('code'), 'email_verification_required',
                (path, resp.data))
        # Wrong code fails, right code verifies, then gate opens
        wrong = '000000' if code != '000000' else '111111'
        self.assertEqual(self.client.post(
            '/api/auth/email/verify-otp', {'code': wrong},
            format='json').status_code, 400)
        ok = self.client.post(
            '/api/auth/email/verify-otp', {'code': code}, format='json')
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertTrue(ok.data['security']['email_verified'])
        resp = self.client.post(
            '/api/trade/order',
            {'symbol': 'BTCUSDT', 'side': 'buy', 'type': 'market',
             'amount': '0.001'}, format='json')
        self.assertNotEqual(resp.data.get('code'),
                            'email_verification_required')

    def test_resend_cooldown_and_expired_code(self):
        r = register(self.client, 'cool@example.com')
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
        # Register just sent one: immediate resend is cooldown 429
        resp = self.client.post('/api/auth/email/send-otp', {},
                                format='json')
        self.assertEqual(resp.status_code, 429, resp.data)
        code = self._code_from_mail()
        AccountSecurity.objects.filter(
            account__email='cool@example.com').update(
            email_verify_otp_expires_at=timezone.now() - timedelta(minutes=1))
        resp = self.client.post('/api/auth/email/verify-otp',
                                {'code': code}, format='json')
        self.assertEqual(resp.status_code, 400, resp.data)

    def test_register_email_failure_still_creates_account(self):
        with patch('apps.authentication.verification.EmailMultiAlternatives.send',
                   side_effect=Exception('smtp down')):
            r = register(self.client, 'failmail@example.com')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertFalse(r.data['verification_email_sent'])
        self.assertIn('verification_email_error', r.data)
