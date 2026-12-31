"""Superadmin UI/UX fix tests (2026-12-29): missing money models
registered read-only with secrets excluded, trading/KYC locked,
honest dashboard metrics, deposits queue approve/reject through
the same audited services as the React admin API."""
from datetime import date, timedelta
from decimal import Decimal

from django.contrib import admin
from django.contrib.auth.models import Group, User
from django.test import Client, TestCase
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.authentication.models import (
    AccountSecurity, GoalignAccount, MemberProfile, VipActivation,
)
from apps.payments.models import (
    DepositAddressConfig, DepositAddressPool, ManualDeposit,
    UserDepositAddress,
)
from apps.trading.models import KYCApplication, Order
from apps.wallets.models import Balance, WithdrawalRequest
from config.admin_site import super_admin_site
from apps.authentication.test_helpers import enrol_totp, totp_code

SECRET_MARKER = 'SECRET-MARKER-DO-NOT-RENDER'


class SuperadminFixTests(TestCase):
    def setUp(self):
        self.account = GoalignAccount.objects.create(
            email='trader@example.com', display_name='Trader')
        self.admin_account = GoalignAccount.objects.create(
            email='admin@goaling.us', display_name='Admin',
            is_admin=True)
        self.superuser = User.objects.create_superuser(
            username='gadwaytech', email='admin@goaling.us',
            password='Super!12345')
        group, _ = Group.objects.get_or_create(name='SUPERADMIN')
        self.superuser.groups.add(group)
        self.client = Client()
        enrol_totp(self.admin_account.id)
        self.client.force_login(self.superuser)

    def make_deposit(self, account=None, **overrides):
        defaults = {
            'account': account or self.account,
            'asset': 'BTC', 'network': 'BTC',
            'amount': Decimal('0.5'),
            'tx_reference': '',
            'channel': 'shared',
            'destination_address': 'bc1qexampleaddress',
            'proof_note': 'Investment',
            'status': 'pending',
            'verification_status': 'admin_review',
        }
        defaults.update(overrides)
        return ManualDeposit.objects.create(**defaults)

    def test_money_models_registered(self):
        for model in (
                ManualDeposit, DepositAddressConfig,
                UserDepositAddress, DepositAddressPool,
                MemberProfile, VipActivation, AccountSecurity):
            self.assertIn(model, admin.site._registry, model)

    def test_new_changelists_load_for_superadmin(self):
        for path in (
                '/admin/payments/manualdeposit/',
                '/admin/payments/depositaddressconfig/',
                '/admin/payments/userdepositaddress/',
                '/admin/payments/depositaddresspool/',
                '/admin/authentication/memberprofile/',
                '/admin/authentication/vipactivation/',
                '/admin/authentication/accountsecurity/',
                '/admin/deposits-queue/',
                '/admin/',
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)

    def test_secret_fields_never_rendered(self):
        MemberProfile.objects.create(
            account=self.account, referral_code='M1234567',
            safe_password_hash=SECRET_MARKER)
        AccountSecurity.objects.create(
            account=self.account, email_verified=True,
            totp_enabled=True, totp_secret=SECRET_MARKER,
            email_verify_otp_hash=SECRET_MARKER)
        for path in (
                '/admin/authentication/memberprofile/',
                '/admin/authentication/accountsecurity/',
        ):
            response = self.client.get(path)
            self.assertNotContains(response, SECRET_MARKER)
        profile = MemberProfile.objects.get(account=self.account)
        response = self.client.get(
            f'/admin/authentication/memberprofile/{profile.id}/change/')
        self.assertNotContains(response, SECRET_MARKER)
        security = AccountSecurity.objects.get(account=self.account)
        response = self.client.get(
            f'/admin/authentication/accountsecurity/{security.id}/change/')
        self.assertNotContains(response, SECRET_MARKER)

    def test_readonly_models_reject_change_and_delete(self):
        order = Order.objects.create(
            user=self.account, symbol='BTCUSDT', side='buy',
            type='market', price=Decimal('100'),
            amount=Decimal('1'), status='open')
        deposit = self.make_deposit()
        kyc = KYCApplication.objects.create(
            user=self.account, full_name='Trader',
            date_of_birth=date(1990, 1, 1), address='Somewhere',
            id_document_base64='Zm9v')
        for path in (
                f'/admin/trading/order/{order.id}/change/',
                f'/admin/trading/order/{order.id}/delete/',
                f'/admin/payments/manualdeposit/{deposit.id}/change/',
                f'/admin/payments/manualdeposit/{deposit.id}/delete/',
                f'/admin/trading/kycapplication/{kyc.id}/delete/',
        ):
            response = self.client.post(path, {'post': 'yes'})
            self.assertIn(response.status_code, (302, 403), path)
        self.assertTrue(Order.objects.filter(id=order.id).exists())
        self.assertTrue(
            ManualDeposit.objects.filter(id=deposit.id).exists())
        self.assertTrue(
            KYCApplication.objects.filter(id=kyc.id).exists())
        order.refresh_from_db()
        self.assertEqual(order.amount, Decimal('1'))

    def test_dashboard_metrics_are_honest(self):
        # No orders: active traders must be a real 0.
        metrics = super_admin_site.get_dashboard_metrics()
        self.assertEqual(metrics['active_traders'], 0)
        self.assertEqual(metrics['pending_deposits_count'], 0)

        self.make_deposit(
            status='approved', credited=True,
            verified_amount=Decimal('0.25'))
        self.make_deposit(
            asset='USDT', network='TRC20', amount=Decimal('100'),
            status='approved', credited=True,
            verified_amount=Decimal('100'))
        # withdrawal_requests.user_id FK points at the users table.
        WithdrawalRequest.objects.create(
            user_id=self.account.id, asset='ETH', network='ERC20',
            amount=Decimal('2'), address='0xabc',
            status='pending', idempotency_key='test-wd-1')
        VipActivation.objects.create(
            account=self.account, level=1,
            price_usdt=Decimal('50'),
            daily_transfer_limit=Decimal('10'),
            monthly_transfer_limit=Decimal('30'),
            validity_days=60, status='active',
            idempotency_key='test-key-1',
            expires_at=timezone.now() + timedelta(days=60))

        metrics = super_admin_site.get_dashboard_metrics()
        self.assertEqual(
            metrics['deposits_by_asset'],
            [{'asset': 'BTC', 'amount': '0.25'},
             {'asset': 'USDT', 'amount': '100.00'}])
        self.assertEqual(
            metrics['pending_wds_by_asset'],
            [{'asset': 'ETH', 'amount': '2.00'}])
        self.assertEqual(metrics['vip_revenue'], '50.00')
        self.assertEqual(
            Decimal(metrics['platform_revenue']),
            Decimal(metrics['trade_fees']) + Decimal('50'))

    def test_deposit_queue_approve_maker_checker_credits(self):
        deposit = self.make_deposit()
        Balance.objects.create(
            user_id=self.account.id, asset='BTC', account_type='spot',
            total=Decimal('0'), available=Decimal('0'),
            locked=Decimal('0'))
        response = self.client.post(
            '/admin/api/deposit-action/', {
                'deposit_id': str(deposit.id),
                'action': 'approve',
                'verified_amount': '0.5',
                'reason': 'Checked wallet',
                'totp_code': totp_code(),
                'next': '/admin/deposits-queue/',
            })
        self.assertEqual(response.status_code, 302)
        deposit.refresh_from_db()
        # First approval only: nothing credited yet.
        self.assertEqual(deposit.status, 'pending')
        self.assertFalse(deposit.credited)
        self.assertEqual(
            deposit.verification_status, 'awaiting_second_approval')
        # Same admin again: blocked.
        self.client.post(
            '/admin/api/deposit-action/', {
                'deposit_id': str(deposit.id),
                'action': 'approve',
                'verified_amount': '0.5',
                'reason': 'Second by same admin',
                'totp_code': totp_code(),
                'next': '/admin/deposits-queue/',
            })
        deposit.refresh_from_db()
        self.assertFalse(deposit.credited)
        # Second distinct admin credits through the same service.
        second = GoalignAccount.objects.create(
            email='admin2@goaling.us', is_admin=True)
        from apps.payments.manual_deposits import approve_manual_deposit
        dep, err, status_code = approve_manual_deposit(
            deposit.id, second, note='Confirmed in wallet',
            verified_amount='0.5')
        self.assertIsNone(err)
        self.assertEqual(status_code, 200)
        deposit.refresh_from_db()
        self.assertEqual(deposit.status, 'approved')
        self.assertTrue(deposit.credited)
        balance = Balance.objects.get(
            user_id=self.account.id, asset='BTC', account_type='spot')
        self.assertEqual(balance.available, Decimal('0.5'))
        self.assertTrue(AuditLog.objects.filter(
            action='MANUAL_DEPOSIT_NO_TXID_FIRST_APPROVAL').exists())

    def test_deposit_queue_self_approval_blocked(self):
        deposit = self.make_deposit(account=self.admin_account)
        response = self.client.post(
            '/admin/api/deposit-action/', {
                'deposit_id': str(deposit.id),
                'action': 'approve',
                'verified_amount': '0.5',
                'reason': 'Self approval attempt',
                'totp_code': totp_code(),
                'next': '/admin/deposits-queue/',
            })
        self.assertEqual(response.status_code, 302)
        deposit.refresh_from_db()
        self.assertEqual(deposit.status, 'pending')
        self.assertFalse(deposit.credited)

    def test_deposit_queue_reject_requires_reason_and_audits(self):
        deposit = self.make_deposit()
        self.client.post('/admin/api/deposit-action/', {
            'deposit_id': str(deposit.id), 'action': 'reject',
            'reason': '', 'totp_code': totp_code(),
            'next': '/admin/deposits-queue/',
        })
        deposit.refresh_from_db()
        self.assertEqual(deposit.status, 'pending')
        self.client.post('/admin/api/deposit-action/', {
            'deposit_id': str(deposit.id), 'action': 'reject',
            'reason': 'No payment received',
            'totp_code': totp_code(),
            'next': '/admin/deposits-queue/',
        })
        deposit.refresh_from_db()
        self.assertEqual(deposit.status, 'rejected')
        self.assertTrue(AuditLog.objects.filter(
            action='MANUAL_DEPOSIT_REJECTED').exists())

    def test_account_change_requires_reason(self):
        url = (f'/admin/authentication/goalignaccount/'
               f'{self.account.id}/change/')
        base = {
            'email': self.account.email,
            'display_name': 'Trader',
            'vip_level': '3',
            'kyc_status': 'unverified',
            'web3_sol_address': '',
            '_save': 'Save',
        }
        response = self.client.post(url, base)
        self.assertEqual(response.status_code, 200)
        self.account.refresh_from_db()
        self.assertEqual(self.account.vip_level, 0)

        response = self.client.post(
            url, {**base, 'change_reason': 'Owner approved upgrade',
                  'totp_code': totp_code()})
        self.assertEqual(response.status_code, 302)
        self.account.refresh_from_db()
        self.assertEqual(self.account.vip_level, 3)
        entry = AuditLog.objects.filter(
            action='ADMIN_VIP_CHANGE').latest('timestamp')
        self.assertEqual(
            entry.metadata.get('reason'), 'Owner approved upgrade')

    def test_login_page_has_forgot_password_and_plain_labels(self):
        self.client.logout()
        response = self.client.get('/admin/login/')
        self.assertContains(response, 'Forgot password?')
        self.assertContains(response, '/accounts/password-reset/')
        self.assertContains(response, 'placeholder="gadwaytech"')
        self.assertNotContains(response, '256-Bit')
        self.assertNotContains(response, 'Goalign')
