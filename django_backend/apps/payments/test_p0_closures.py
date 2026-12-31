"""P0 money-hole closures: mandatory admin TOTP, no-txid
maker-checker limits, fake-deposit reversal command."""
import io
import json
import os
import tempfile
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.authentication.models import AccountSecurity, GoalignAccount
from apps.authentication.test_helpers import enrol_totp, totp_code
from apps.ledger.models import LedgerTransaction
from apps.ledger.services import post_ledger_transaction
from apps.payments.models import ManualDeposit
from apps.wallets.models import Balance, WithdrawalRequest

PASSWORD = 'Str0ng!Passw0rd#2026'


def register(client, email):
    response = client.post(
        '/api/auth/register',
        {'email': email, 'password': PASSWORD}, format='json')
    assert response.status_code == 201, response.data
    AccountSecurity.objects.update_or_create(
        account_id=response.data['user']['id'],
        defaults={'email_verified': True})
    return response.data


class MandatoryAdminTotpTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.admin = register(self.client, 'p0-admin@example.com')
        self.target = register(self.client, 'p0-target@example.com')
        self.admin_id = self.admin['user']['id']
        self.target_id = self.target['user']['id']
        GoalignAccount.objects.filter(
            id=self.admin_id).update(is_admin=True)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.admin['access']}")

    def test_unenrolled_admin_blocked_everywhere(self):
        wd = WithdrawalRequest.objects.create(
            user_id=self.target_id, asset='USDT',
            amount=Decimal('10'), address='TExample',
            network='TRC20', status='pending',
            idempotency_key='p0-wd')
        dep = ManualDeposit.objects.create(
            account_id=self.target_id, asset='BTC', network='BTC',
            amount=Decimal('0.5'), channel='shared',
            destination_address='bc1qexample',
            verification_status='admin_review')
        cases = [
            (f'/api/admin/user/{self.target_id}/fund',
             {'asset': 'USDT', 'amount': '10', 'reason': 'test fund',
              'idempotency_key': 'p0-fund'}),
            (f'/api/admin/user/{self.target_id}/vip',
             {'vip_level': 2}),
            (f'/api/admin/user/{self.target_id}/kyc',
             {'kyc_status': 'verified'}),
            (f'/api/admin/withdrawals/{wd.withdrawal_uuid}/approve',
             {'provider_txid': 'a' * 64}),
            (f'/api/admin/withdrawals/{wd.withdrawal_uuid}/reject',
             {'reason': 'no'}),
            (f'/api/admin/deposits/manual/{dep.id}/approve',
             {'verified_amount': '0.5', 'admin_note': 'checked'}),
            (f'/api/admin/deposits/manual/{dep.id}/reject',
             {'admin_note': 'no payment'}),
        ]
        for url, body in cases:
            response = self.client.post(url, body, format='json')
            self.assertEqual(response.status_code, 403, (url, response.data))
            self.assertEqual(
                response.data['code'], 'totp_enrollment_required', url)
        dep.refresh_from_db()
        self.assertFalse(dep.credited)
        wd.refresh_from_db()
        self.assertEqual(wd.status, 'pending')

    def test_enrolled_admin_needs_fresh_code(self):
        enrol_totp(self.admin_id)
        response = self.client.post(
            f'/api/admin/user/{self.target_id}/vip',
            {'vip_level': 2}, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['code'], 'totp_required')
        response = self.client.post(
            f'/api/admin/user/{self.target_id}/vip',
            {'vip_level': 2, 'totp_code': '000000'}, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['code'], 'totp_invalid')
        response = self.client.post(
            f'/api/admin/user/{self.target_id}/vip',
            {'vip_level': 2, 'totp_code': totp_code()},
            format='json')
        self.assertEqual(response.status_code, 200, response.data)


class NoTxidLimitsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.admin = register(self.client, 'p0-maker@example.com')
        self.target = register(self.client, 'p0-depositor@example.com')
        GoalignAccount.objects.filter(
            id=self.admin['user']['id']).update(is_admin=True)
        enrol_totp(self.admin['user']['id'])
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.admin['access']}")
        self.dep = ManualDeposit.objects.create(
            account_id=self.target['user']['id'], asset='BTC',
            network='BTC', amount=Decimal('5'), channel='shared',
            destination_address='bc1qexample',
            verification_status='admin_review')

    def approve(self, amount):
        return self.client.post(
            f'/api/admin/deposits/manual/{self.dep.id}/approve',
            {'verified_amount': amount,
             'admin_note': 'Checked wallet',
             'totp_code': totp_code()}, format='json')

    def test_cap_blocks_large_no_txid(self):
        response = self.approve('2')  # BTC cap is 1
        self.assertEqual(response.status_code, 409, response.data)
        self.dep.refresh_from_db()
        self.assertEqual(self.dep.verification_status, 'admin_review')
        self.assertIsNone(self.dep.no_txid_first_approver_id)

    def test_disabled_mode_blocks_no_txid(self):
        with patch.dict(os.environ,
                        {'DEPOSIT_NO_TXID_MODE': 'disabled'}):
            response = self.approve('0.5')
        self.assertEqual(response.status_code, 409, response.data)
        self.dep.refresh_from_db()
        self.assertFalse(self.dep.credited)


class FakeDepositReversalTests(TestCase):
    def setUp(self):
        self.account = GoalignAccount.objects.create(
            email='fake@example.com')
        # Force the production account id shape used by defaults.
        self.dep = ManualDeposit.objects.create(
            account=self.account, asset='BTC', network='BTC',
            amount=Decimal('0.2'), verified_amount=Decimal('0.2'),
            channel='shared', destination_address='bc1qshared',
            tx_reference='f' * 64, status='approved',
            verification_status='admin_approved', credited=True)
        post_ledger_transaction(
            reference_id=f'MANUAL_DEP_{self.dep.id}',
            transaction_type='MANUAL_DEPOSIT',
            description='fake credit fixture',
            entries=[
                {'user': self.account, 'account_type': 'spot',
                 'asset': 'BTC', 'direction': 'credit',
                 'amount': Decimal('0.2')},
                {'user': None,
                 'account_type': 'system_manual_deposits',
                 'asset': 'BTC', 'direction': 'debit',
                 'amount': Decimal('0.2')},
            ])

    def run_cmd(self, *extra, env=None):
        out = io.StringIO()
        with patch.dict(os.environ, env or {}, clear=False):
            if env is None:
                os.environ.pop('CONFIRM_FAKE_DEPOSIT_REVERSAL', None)
            call_command(
                'reverse_fake_deposit',
                '--account-id', str(self.account.id), *extra,
                stdout=out)
        return out.getvalue()

    def balance(self):
        return Balance.objects.get(
            user_id=self.account.id, asset='BTC',
            account_type='spot').available

    def test_dry_run_changes_nothing(self):
        output = self.run_cmd()
        self.assertIn('DRY RUN', output)
        self.assertIn('"safe_to_reverse": true', output)
        self.assertEqual(self.balance(), Decimal('0.2'))
        self.assertFalse(LedgerTransaction.objects.filter(
            transaction_type='REVERSAL').exists())

    def test_execute_requires_typed_confirmation_and_backup(self):
        with self.assertRaises(CommandError):
            self.run_cmd('--execute')
        self.assertEqual(self.balance(), Decimal('0.2'))

    def test_execute_reverses_once_with_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            backup = os.path.join(tmp, 'backup.json')
            output = self.run_cmd(
                '--execute', '--backup-file', backup,
                env={'CONFIRM_FAKE_DEPOSIT_REVERSAL':
                     f'REVERSE 0.2 BTC ACCOUNT {self.account.id}'})
            self.assertTrue(os.path.exists(backup))
            with open(backup) as fh:
                saved = json.load(fh)
            self.assertEqual(
                saved['report']['balance_before']['available'],
                '0.20000000')
        self.assertIn('"reversed": true', output)
        self.assertEqual(self.balance(), Decimal('0'))
        orig = LedgerTransaction.objects.get(
            reference_id=f'MANUAL_DEP_{self.dep.id}')
        self.assertEqual(orig.status, 'reversed')
        entry = AuditLog.objects.get(action='FAKE_DEPOSIT_REVERSED')
        self.assertEqual(
            entry.metadata['reason'], 'owner-approved 2026-12-31')
        self.assertEqual(entry.target_account_id, self.account.id)
        # Second run: proof fails, nothing moves again.
        with self.assertRaises(CommandError):
            self.run_cmd()
        self.assertEqual(self.balance(), Decimal('0'))

    def test_spent_balance_blocks_reversal(self):
        Balance.objects.filter(
            user_id=self.account.id, asset='BTC').update(
            total=Decimal('0.05'), available=Decimal('0.05'))
        with self.assertRaises(CommandError):
            self.run_cmd()
        self.assertFalse(LedgerTransaction.objects.filter(
            transaction_type='REVERSAL').exists())
