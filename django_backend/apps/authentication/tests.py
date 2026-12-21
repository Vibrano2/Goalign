from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient, APIRequestFactory

from apps.authentication.models import GoalignAccount, GoalignProfile
from apps.authentication.permissions import IsFinanceOperator, IsSuperAdmin

STRONG_PASSWORD = 'Str0ng!Passw0rd#42'


def register(client, email, password=STRONG_PASSWORD, **extra):
    return client.post(
        '/api/auth/register',
        {'email': email, 'password': password, **extra},
        format='json',
    )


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
