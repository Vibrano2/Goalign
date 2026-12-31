"""Regression tests for the 2026-12-31 backend audit fix batch.

Covers: admin-template XSS escaping, production settings defaults,
DRF NUM_PROXIES, AdminFundUserView caps/reason/idempotency/self-fund,
failed-deposit no-txid block, step-up fail-closed + Django-admin
TOTP step-up, rejected-deposit output un-burn, ledger double
reversal, CSV formula injection + admin next validation, staff-only
dashboard gate, GoalignAccount admin secret exclusion, KYC submit
validation, wallet-transfer whitelist/idempotency/audit, and safe
password strength + row-locked attempts.
"""
import base64
import re
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import Client, RequestFactory, TestCase
from rest_framework.test import APIClient

from apps.audit.export import serialize_csv_val
from apps.audit.models import AuditLog
from apps.authentication.member import check_safe_password, ensure_member_profile
from apps.authentication.models import (
    AccountSecurity, GoalignAccount, MemberProfile,
)
from apps.authentication.verification import _totp_at, generate_totp_secret
from apps.ledger.models import LedgerTransaction
from apps.ledger.services import (
    FinancialError, post_ledger_transaction, reverse_transaction,
)
from apps.payments.manual_deposits import (
    _claim_conflict, approve_manual_deposit, reject_manual_deposit,
)
from apps.payments.models import ManualDeposit
from apps.trading.models import KYCApplication, P2PAd, P2POrder
from apps.wallets.models import Balance, WithdrawalRequest
from config.admin_site import super_admin_site

PASSWORD = 'Str0ng!Passw0rd'
BASE_DIR = Path(settings.BASE_DIR)
PNG_1PX = (
    'data:image/png;base64,'
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8'
    'Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=')


def register(client, email):
    response = client.post(
        '/api/auth/register',
        {'email': email, 'password': PASSWORD}, format='json')
    assert response.status_code == 201, response.data
    AccountSecurity.objects.update_or_create(
        account_id=response.data['user']['id'],
        defaults={'email_verified': True})
    return response.data


def balance(account_id, asset='USDT', account_type='spot'):
    row = Balance.objects.filter(
        user_id=account_id, asset=asset,
        account_type=account_type).first()
    return row.available if row else Decimal('0')


def set_balance(account_id, amount, asset='USDT', account_type='spot'):
    Balance.objects.update_or_create(
        user_id=account_id, asset=asset, account_type=account_type,
        defaults={'total': Decimal(amount),
                  'available': Decimal(amount), 'locked': Decimal('0')})


class StaticConfigTests(TestCase):
    def test_admin_templates_escape_user_data_in_inline_handlers(self):
        offenders = []
        for path in sorted((BASE_DIR / 'templates' / 'admin').glob('*.html')):
            text = path.read_text()
            for handler in re.findall(r'on\w+="([^"]*)"', text):
                for var in re.findall(r'\{\{(.*?)\}\}', handler):
                    if 'escapejs' not in var:
                        offenders.append(f'{path.name}: {var.strip()}')
        self.assertEqual(offenders, [])

    def test_wsgi_asgi_default_production_manage_dev(self):
        for name in ('wsgi.py', 'asgi.py'):
            text = (BASE_DIR / 'config' / name).read_text()
            self.assertIn('config.settings.production', text, name)
            self.assertNotIn('config.settings.development', text, name)
        self.assertIn('config.settings.development',
                      (BASE_DIR / 'manage.py').read_text())
        dockerfile = (BASE_DIR / 'Dockerfile').read_text()
        self.assertIn('DJANGO_SETTINGS_MODULE=config.settings.production',
                      dockerfile)

    def test_drf_num_proxies_defaults_zero(self):
        self.assertEqual(settings.REST_FRAMEWORK.get('NUM_PROXIES'), 0)


class AdminFundTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.admin = register(self.client, 'fund-admin@example.com')
        self.target = register(self.client, 'fund-target@example.com')
        self.admin_id = self.admin['user']['id']
        self.target_id = self.target['user']['id']
        GoalignAccount.objects.filter(id=self.admin_id).update(is_admin=True)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.admin['access']}")
        self.target_start = balance(self.target_id)
        self.admin_start = balance(self.admin_id)
        self.target_btc_start = balance(self.target_id, 'BTC')

    def fund(self, target=None, **body):
        payload = {'asset': 'USDT', 'amount': '100',
                   'reason': 'Manual correction',
                   'idempotency_key': 'fund-key-1'}
        payload.update(body)
        return self.client.post(
            f"/api/admin/user/{target or self.target_id}/fund",
            payload, format='json')

    def test_reason_and_idempotency_key_required(self):
        for body in ({'reason': ''}, {'reason': '   '},
                     {'idempotency_key': ''}):
            response = self.fund(**body)
            self.assertEqual(response.status_code, 400, body)
        self.assertEqual(
            balance(self.target_id), self.target_start)

    def test_per_asset_caps(self):
        for asset, amount in (('USDT', '100000.01'), ('BTC', '1.01'),
                              ('ETH', '50.01'), ('SOL', '5000.01')):
            response = self.fund(asset=asset, amount=amount,
                                 idempotency_key=f'cap-{asset}')
            self.assertEqual(response.status_code, 400, asset)
        response = self.fund(asset='BTC', amount='1',
                             idempotency_key='cap-ok')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(balance(self.target_id, 'BTC'),
                         self.target_btc_start + Decimal('1'))

    def test_self_fund_blocked(self):
        response = self.fund(target=self.admin_id)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(balance(self.admin_id), self.admin_start)

    def test_idempotent_replay_and_payload_mismatch(self):
        first = self.fund()
        self.assertEqual(first.status_code, 200, first.data)
        replay = self.fund()
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertEqual(balance(self.target_id),
                         self.target_start + Decimal('100'))
        self.assertEqual(
            AuditLog.objects.filter(action='ADMIN_FUND_USER').count(), 1)
        entry = AuditLog.objects.get(action='ADMIN_FUND_USER')
        self.assertEqual(entry.metadata['reason'], 'Manual correction')
        mismatch = self.fund(amount='101')
        self.assertEqual(mismatch.status_code, 409)
        self.assertEqual(balance(self.target_id),
                         self.target_start + Decimal('100'))


class DepositFixTests(TestCase):
    def setUp(self):
        self.account = GoalignAccount.objects.create(
            email='dep-user@example.com')
        self.admin = GoalignAccount.objects.create(
            email='dep-admin@example.com', is_admin=True)

    def make_deposit(self, **overrides):
        defaults = {
            'account': self.account, 'asset': 'USDT',
            'network': 'TRC20', 'amount': Decimal('50'),
            'tx_reference': '', 'channel': 'shared',
            'destination_address': 'TExampleAddress',
            'status': 'pending',
            'verification_status': 'admin_review',
        }
        defaults.update(overrides)
        return ManualDeposit.objects.create(**defaults)

    def test_failed_deposit_cannot_no_txid_approve(self):
        dep = self.make_deposit(
            verification_status='failed',
            verification_reason='Transaction pays a different address.')
        result, err, status_code = approve_manual_deposit(
            dep.id, self.admin, verified_amount='50')
        self.assertIsNone(result)
        self.assertEqual(status_code, 409)
        self.assertIn('transaction', err.lower())
        self.assertEqual(balance(self.account.id), Decimal('0'))

    def test_admin_review_no_txid_approve_still_works(self):
        dep = self.make_deposit()
        result, err, status_code = approve_manual_deposit(
            dep.id, self.admin, verified_amount='50')
        self.assertIsNone(err)
        self.assertEqual(status_code, 200)
        self.assertTrue(result.credited)
        self.assertEqual(balance(self.account.id), Decimal('50'))

    def test_rejected_deposit_unburns_output(self):
        dep = self.make_deposit(
            tx_reference='a' * 64,
            tx_reference_normalized='a' * 64,
            output_index=0, output_indexes=[0],
            verification_status='pending_confirmation')
        result, err, status_code = reject_manual_deposit(
            dep.id, self.admin, note='Wrong amount')
        self.assertIsNone(err)
        self.assertEqual(status_code, 200)
        result.refresh_from_db()
        self.assertIsNone(result.output_index)
        self.assertEqual(result.output_indexes, [])
        # A fresh claim of the same output is no longer blocked.
        other = self.make_deposit(
            tx_reference='a' * 64,
            tx_reference_normalized='a' * 64,
            verification_status='unverified')
        self.assertIsNone(_claim_conflict(other, [0]))
        other.output_index = 0
        other.output_indexes = [0]
        other.save(update_fields=['output_index', 'output_indexes'])

    def test_claim_conflict_excludes_legacy_rejected(self):
        legacy = self.make_deposit(
            tx_reference='b' * 64,
            tx_reference_normalized='b' * 64,
            output_index=1, output_indexes=[1], status='rejected',
            verification_status='pending_confirmation')
        other = self.make_deposit(
            tx_reference='b' * 64,
            tx_reference_normalized='b' * 64,
            verification_status='unverified')
        self.assertIsNone(_claim_conflict(other, [1]))
        other.output_index = 1
        other.output_indexes = [1]
        # Unique constraint must also exclude rejected rows.
        other.save(update_fields=['output_index', 'output_indexes'])
        self.assertEqual(legacy.status, 'rejected')


class LedgerReversalTests(TestCase):
    def test_double_reversal_blocked(self):
        account = GoalignAccount.objects.create(
            email='ledger-user@example.com')
        post_ledger_transaction(
            reference_id='AUDIT_FIX_FUND', transaction_type='TEST',
            description='fund',
            entries=[
                {'user': account, 'account_type': 'spot',
                 'asset': 'USDT', 'direction': 'credit',
                 'amount': Decimal('100')},
                {'user': None, 'account_type': 'system',
                 'asset': 'USDT', 'direction': 'debit',
                 'amount': Decimal('100')},
            ])
        reverse_transaction('AUDIT_FIX_FUND', 'AUDIT_FIX_REV1')
        self.assertEqual(balance(account.id), Decimal('0'))
        with self.assertRaises(FinancialError):
            reverse_transaction('AUDIT_FIX_FUND', 'AUDIT_FIX_REV2')
        self.assertEqual(balance(account.id), Decimal('0'))
        self.assertFalse(LedgerTransaction.objects.filter(
            reference_id='AUDIT_FIX_REV2').exists())


class CsvAndRedirectTests(TestCase):
    def test_csv_formula_injection_sanitized(self):
        for raw in ('=2+5', '+2+5', '-2+5', '@SUM(A1:A2)',
                    '\t=2+5', '\r=2+5', '  =2+5', '|calc'):
            self.assertTrue(
                serialize_csv_val(raw).startswith("'"), raw)
        self.assertEqual(serialize_csv_val('normal@example.com'),
                         'normal@example.com')
        self.assertEqual(serialize_csv_val(Decimal('-5')), '-5.00000000'
                         .rstrip('0').rstrip('.'))

    def test_admin_next_redirect_validated(self):
        account = GoalignAccount.objects.create(
            email='kyc-target@example.com', kyc_status='pending')
        app = KYCApplication.objects.create(
            user=account, full_name='Kyc Target',
            date_of_birth=date(1990, 1, 1), address='1 Street',
            id_document_base64=PNG_1PX)
        superuser = User.objects.create_superuser(
            username='rootadmin', email='root@example.com',
            password=PASSWORD)
        group, _ = Group.objects.get_or_create(name='SUPERADMIN')
        superuser.groups.add(group)
        client = Client()
        client.force_login(superuser)
        for evil in ('https://evil.example/phish',
                     '//evil.example/phish',
                     'javascript:alert(1)'):
            response = client.post('/admin/api/kyc-action/', {
                'application_id': app.id, 'action': 'approve',
                'next': evil})
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response['Location'], '/admin/kyc-queue/')
        response = client.post('/admin/api/kyc-action/', {
            'application_id': app.id, 'action': 'approve',
            'next': '/admin/kyc-queue/?status=all'})
        self.assertEqual(response['Location'],
                         '/admin/kyc-queue/?status=all')


class DashboardGateTests(TestCase):
    def test_staff_only_no_dashboard_or_metrics(self):
        staff = User.objects.create_user(
            username='staffonly', email='staff@example.com',
            password=PASSWORD, is_staff=True)
        client = Client()
        client.force_login(staff)
        response = client.get('/admin/')
        self.assertEqual(response.status_code, 403)
        request = RequestFactory().get('/admin/')
        request.user = staff
        self.assertEqual(
            super_admin_site.each_context(request)['metrics'], {})

    def test_goaling_admin_gets_dashboard(self):
        GoalignAccount.objects.create(
            email='dash-admin@example.com', is_admin=True)
        user = User.objects.create_superuser(
            username='dashadmin', email='dash-admin@example.com',
            password=PASSWORD)
        group, _ = Group.objects.get_or_create(name='SUPERADMIN')
        user.groups.add(group)
        client = Client()
        client.force_login(user)
        self.assertEqual(client.get('/admin/').status_code, 200)
        request = RequestFactory().get('/admin/')
        request.user = user
        self.assertIn(
            'total_users',
            super_admin_site.each_context(request)['metrics'])


class GoalignAccountAdminTests(TestCase):
    def test_password_hash_excluded_email_readonly(self):
        account = GoalignAccount.objects.create(
            email='secret-hash@example.com',
            password_hash='HASH-MARKER-DO-NOT-RENDER')
        model_admin = admin.site._registry[GoalignAccount]
        self.assertIn('password_hash', model_admin.exclude or ())
        request = RequestFactory().get('/admin/')
        request.user = User.objects.create_superuser(
            username='hashadmin', email='hash-admin@example.com',
            password=PASSWORD)
        readonly = model_admin.get_readonly_fields(request, account)
        self.assertIn('email', readonly)
        form_class = model_admin.get_form(request, account)
        self.assertNotIn('password_hash', form_class.base_fields)
        client = Client()
        client.force_login(request.user)
        response = client.get(
            f'/admin/authentication/goalignaccount/{account.id}/change/')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'HASH-MARKER-DO-NOT-RENDER')


class StepUpTests(TestCase):
    def test_api_step_up_fails_closed_unresolved_admin(self):
        from apps.payments.views import _admin_step_up as payments_step_up
        from apps.trading.views import _admin_step_up as trading_step_up
        user = User.objects.create_user(
            username='grouponly', email='group-only@example.com',
            password=PASSWORD)
        group, _ = Group.objects.get_or_create(name='ADMIN')
        user.groups.add(group)
        factory = RequestFactory()
        for helper in (trading_step_up, payments_step_up):
            request = factory.post('/api/admin/action', {})
            request.user = user
            request.data = {}
            result = helper(request)
            error = result[1] if isinstance(result, tuple) else result
            self.assertIsNotNone(error)
            self.assertEqual(error.status_code, 403)


class DjangoAdminStepUpTests(TestCase):
    def setUp(self):
        self.account = GoalignAccount.objects.create(
            email='stepup-user@example.com')
        self.admin_account = GoalignAccount.objects.create(
            email='stepup-admin@example.com', is_admin=True)
        self.secret = generate_totp_secret()
        AccountSecurity.objects.create(
            account=self.admin_account, email_verified=True,
            totp_enabled=True, totp_secret=self.secret)
        self.superuser = User.objects.create_superuser(
            username='stepupadmin', email='stepup-admin@example.com',
            password=PASSWORD)
        group, _ = Group.objects.get_or_create(name='SUPERADMIN')
        self.superuser.groups.add(group)
        self.client = Client()
        self.client.force_login(self.superuser)

    def totp(self):
        return _totp_at(self.secret, int(time.time() // 30))

    def test_withdrawal_reject_requires_totp(self):
        set_balance(self.account.id, '0')
        Balance.objects.filter(user_id=self.account.id).update(
            total=Decimal('10'), available=Decimal('0'),
            locked=Decimal('10'))
        wd = WithdrawalRequest.objects.create(
            user_id=self.account.id, asset='USDT',
            amount=Decimal('10'), address='TExample',
            network='TRC20', status='pending',
            idempotency_key='wd-stepup-1')
        self.client.post('/admin/api/withdrawal-action/', {
            'withdrawal_uuid': str(wd.withdrawal_uuid),
            'action': 'reject', 'reason': 'bad'})
        wd.refresh_from_db()
        self.assertEqual(wd.status, 'pending')
        self.client.post('/admin/api/withdrawal-action/', {
            'withdrawal_uuid': str(wd.withdrawal_uuid),
            'action': 'reject', 'reason': 'bad',
            'totp_code': self.totp()})
        wd.refresh_from_db()
        self.assertEqual(wd.status, 'rejected')

    def test_deposit_reject_requires_totp(self):
        dep = ManualDeposit.objects.create(
            account=self.account, asset='USDT', network='TRC20',
            amount=Decimal('50'), channel='shared',
            destination_address='TExample', status='pending',
            verification_status='admin_review')
        self.client.post('/admin/api/deposit-action/', {
            'deposit_id': str(dep.id), 'action': 'reject',
            'reason': 'not received'})
        dep.refresh_from_db()
        self.assertEqual(dep.status, 'pending')
        self.client.post('/admin/api/deposit-action/', {
            'deposit_id': str(dep.id), 'action': 'reject',
            'reason': 'not received', 'totp_code': self.totp()})
        dep.refresh_from_db()
        self.assertEqual(dep.status, 'rejected')

    def test_p2p_release_requires_totp(self):
        seller = GoalignAccount.objects.create(
            email='p2p-seller@example.com')
        ad = P2PAd.objects.create(
            user=seller, type='sell', asset='USDT', fiat='USD',
            price=Decimal('1'), total_amount=Decimal('100'),
            available_amount=Decimal('90'), min_limit=Decimal('1'),
            max_limit=Decimal('100'), payment_methods=['Bank'])
        order = P2POrder.objects.create(
            ad=ad, buyer=self.account, seller=seller, asset='USDT',
            fiat='USD', crypto_amount=Decimal('10'),
            fiat_amount=Decimal('10'), price=Decimal('1'),
            status='disputed', payment_method='Bank',
            escrow_locked=True)
        Balance.objects.create(
            user_id=seller.id, asset='USDT', account_type='spot',
            total=Decimal('10'), available=Decimal('0'),
            locked=Decimal('10'))
        self.client.post('/admin/api/p2p-dispute-action/', {
            'order_id': order.id, 'action': 'release_to_buyer',
            'reason': 'paid'})
        order.refresh_from_db()
        self.assertEqual(order.status, 'disputed')
        self.client.post('/admin/api/p2p-dispute-action/', {
            'order_id': order.id, 'action': 'release_to_buyer',
            'reason': 'paid', 'totp_code': self.totp()})
        order.refresh_from_db()
        self.assertEqual(order.status, 'completed')
        self.assertEqual(balance(self.account.id), Decimal('10'))


class KycSubmitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'kyc-user@example.com')
        self.account_id = self.user['user']['id']
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.user['access']}")

    def payload(self, **overrides):
        data = {
            'user_id': self.account_id,
            'full_name': 'Jane Mary Doe',
            'date_of_birth': '1990-05-01',
            'address': '12 Example Street, Lagos, Nigeria',
            'id_type': 'Passport',
            'id_document': PNG_1PX,
        }
        data.update(overrides)
        return data

    def submit(self, **overrides):
        return self.client.post(
            '/api/kyc/request', self.payload(**overrides),
            format='json')

    def test_valid_submission(self):
        response = self.submit()
        self.assertEqual(response.status_code, 200, response.data)
        account = GoalignAccount.objects.get(id=self.account_id)
        self.assertEqual(account.kyc_status, 'pending')

    def test_invalid_submissions_rejected_no_fake_defaults(self):
        young = (date.today() - timedelta(days=365 * 17)).isoformat()
        cases = [
            {'full_name': ''},
            {'full_name': 'J'},
            {'full_name': 'Jane123 Doe'},
            {'full_name': "Jane'; DROP TABLE users; --"},
            {'date_of_birth': ''},
            {'date_of_birth': 'not-a-date'},
            {'date_of_birth': '2999-01-01'},
            {'date_of_birth': young},
            {'address': ''},
            {'address': 'x'},
            {'id_document': ''},
            {'id_document': 'base64_doc_placeholder'},
            {'id_document': 'data:image/png;base64,'
                            + base64.b64encode(b'not an image').decode()},
            {'id_document': 'data:image/svg+xml;base64,'
                            + base64.b64encode(
                                b'<svg onload=alert(1)>').decode()},
            {'id_document': 'data:text/html;base64,'
                            + base64.b64encode(
                                b'<script>alert(1)</script>').decode()},
        ]
        for case in cases:
            response = self.submit(**case)
            self.assertEqual(response.status_code, 400, case)
        self.assertFalse(KYCApplication.objects.filter(
            user_id=self.account_id).exists())
        account = GoalignAccount.objects.get(id=self.account_id)
        self.assertEqual(account.kyc_status, 'unverified')

    def test_oversize_document_rejected(self):
        big = b'\x89PNG\r\n\x1a\n' + b'\x00' * (5 * 1024 * 1024 + 1)
        doc = ('data:image/png;base64,'
               + base64.b64encode(big).decode())
        response = self.submit(id_document=doc)
        self.assertEqual(response.status_code, 400)

    def test_verified_cannot_resubmit(self):
        GoalignAccount.objects.filter(id=self.account_id).update(
            kyc_status='verified')
        response = self.submit()
        self.assertEqual(response.status_code, 409)
        account = GoalignAccount.objects.get(id=self.account_id)
        self.assertEqual(account.kyc_status, 'verified')


class WalletTransferTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'transfer@example.com')
        self.account_id = self.user['user']['id']
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.user['access']}")
        set_balance(self.account_id, '100')

    def transfer(self, **overrides):
        payload = {
            'user_id': self.account_id, 'asset': 'USDT',
            'from_account': 'spot', 'to_account': 'futures',
            'amount': '25', 'idempotency_key': 'xfer-1',
        }
        payload.update(overrides)
        return self.client.post(
            '/api/wallet/transfer', payload, format='json')

    def test_whitelist_amount_and_key_validation(self):
        cases = [
            {'asset': 'FAKECOIN'},
            {'asset': 'USDT; DROP'},
            {'from_account': 'system_deposits'},
            {'to_account': 'admin'},
            {'from_account': 'spot', 'to_account': 'spot'},
            {'amount': '1.000000001'},
            {'amount': 'NaN'},
            {'amount': '-5'},
            {'idempotency_key': ''},
        ]
        for case in cases:
            response = self.transfer(**case)
            self.assertEqual(response.status_code, 400, case)
        self.assertEqual(balance(self.account_id), Decimal('100'))

    def test_transfer_replay_and_audit(self):
        first = self.transfer()
        self.assertEqual(first.status_code, 200, first.data)
        replay = self.transfer()
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertEqual(balance(self.account_id), Decimal('75'))
        self.assertEqual(
            balance(self.account_id, account_type='futures'),
            Decimal('25'))
        self.assertEqual(AuditLog.objects.filter(
            action='WALLET_TRANSFER').count(), 1)
        mismatch = self.transfer(amount='26')
        self.assertEqual(mismatch.status_code, 409)
        self.assertEqual(balance(self.account_id), Decimal('75'))


class SafePasswordTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'safe-user@example.com')
        self.account_id = self.user['user']['id']
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.user['access']}")

    def set_safe(self, safe):
        return self.client.post(
            '/api/auth/safe-password',
            {'current_password': PASSWORD, 'safe_password': safe},
            format='json')

    def test_new_safe_password_min8_and_not_common(self):
        for weak in ('Ab!1234', 'password', '12345678', 'qwerty123'):
            response = self.set_safe(weak)
            self.assertEqual(response.status_code, 400, weak)
        response = self.set_safe('Safe!12345')
        self.assertEqual(response.status_code, 200, response.data)

    def test_existing_short_safe_password_still_works(self):
        account = GoalignAccount.objects.get(id=self.account_id)
        profile = ensure_member_profile(account)
        from django.contrib.auth.hashers import make_password
        profile.safe_password_hash = make_password('Ab!123')
        profile.save(update_fields=['safe_password_hash'])
        ok, err = check_safe_password(profile, 'Ab!123')
        self.assertTrue(ok)
        self.assertIsNone(err)

    def test_attempt_counter_uses_fresh_row(self):
        # A stale in-memory profile must not lose increments made by
        # another request: check_safe_password re-reads under lock.
        account = GoalignAccount.objects.get(id=self.account_id)
        profile = ensure_member_profile(account)
        from django.contrib.auth.hashers import make_password
        profile.safe_password_hash = make_password('Safe!12345')
        profile.save(update_fields=['safe_password_hash'])
        MemberProfile.objects.filter(id=profile.id).update(
            safe_failed_attempts=4)
        ok, err = check_safe_password(profile, 'wrong-password')
        self.assertFalse(ok)
        self.assertEqual(err, 'locked')
        profile.refresh_from_db()
        self.assertIsNotNone(profile.safe_locked_until)
