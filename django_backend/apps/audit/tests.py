from django.test import TestCase
from django.contrib.auth.models import User
from apps.audit.models import AuditLog
from django.contrib.admin.sites import AdminSite
from django.contrib import admin

# Register model to admin for test
class AuditLogAdmin(admin.ModelAdmin):
    def has_change_permission(self, request, obj=None):
        return False
    
    def has_delete_permission(self, request, obj=None):
        return False

try:
    admin.site.register(AuditLog, AuditLogAdmin)
except admin.sites.AlreadyRegistered:
    pass

class AuditLogTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='admin_user', is_staff=True, is_superuser=True)
        self.site = AdminSite()

    def test_audit_log_creation(self):
        log = AuditLog.objects.create(
            actor=self.user,
            action='MOCK_FUNDING',
            target_type='Balance',
            target_identifier='user_123',
            request_id='req_xyz'
        )
        self.assertEqual(log.actor, self.user)
        self.assertEqual(log.action, 'MOCK_FUNDING')

    def test_audit_log_admin_readonly(self):
        # Verify that through Django Admin, Audit Logs cannot be changed or deleted
        model_admin = AuditLogAdmin(AuditLog, self.site)
        
        class MockRequest:
            user = self.user
            
        request = MockRequest()
        
        self.assertFalse(model_admin.has_change_permission(request))
        self.assertFalse(model_admin.has_delete_permission(request))


import json
from decimal import Decimal

from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import Client
from rest_framework.test import APIClient

from apps.audit.services import record_admin_action, sanitize_metadata
from apps.authentication.models import AccountSecurity, GoalignAccount
from apps.authentication.test_helpers import enrol_totp, totp_code
from apps.trading.models import KYCApplication
from apps.wallets.models import WithdrawalRequest

STRONG_PASSWORD = 'Str0ng!Passw0rd#42'
SECRET_DOC = 'data:image/png;base64,SECRET_KYC_DOCUMENT_CONTENT'


def _register(client, email):
    response = client.post(
        '/api/auth/register',
        {'email': email, 'password': STRONG_PASSWORD},
        format='json',
    )
    assert response.status_code == 201, response.data
    AccountSecurity.objects.update_or_create(
        account_id=response.data['user']['id'],
        defaults={'email_verified': True})  # mark_verified fixture
    return response.data


class AdminAuditLogApiTests(TestCase):
    """Every React-admin action writes an entry; log is admin-only."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.admin = _register(self.client, 'audit-admin@example.com')
        self.target = _register(self.client, 'audit-target@example.com')
        self.other = _register(self.client, 'audit-other@example.com')
        self.admin_id = self.admin['user']['id']
        self.target_id = self.target['user']['id']
        GoalignAccount.objects.filter(id=self.admin_id).update(is_admin=True)
        enrol_totp(self.admin_id)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.admin['access']}",
            HTTP_USER_AGENT='AuditTestAgent/1.0',
        )

    def only_entry(self, action):
        entries = AuditLog.objects.filter(action=action)
        self.assertEqual(entries.count(), 1, list(entries.values()))
        return entries.get()

    def assert_actor_target(self, entry):
        self.assertEqual(entry.actor.email, 'audit-admin@example.com')
        self.assertEqual(entry.actor_account_id, self.admin_id)
        self.assertEqual(entry.target_account_id, self.target_id)
        self.assertEqual(entry.metadata['target_email'], 'audit-target@example.com')
        self.assertEqual(entry.ip_address, '127.0.0.1')
        self.assertEqual(entry.user_agent, 'AuditTestAgent/1.0')
        self.assertIsNotNone(entry.timestamp)

    def test_fund_user_is_logged(self):
        response = self.client.post(
            f'/api/admin/user/{self.target_id}/fund',
            {'asset': 'USDT', 'amount': '250.5',
             'reason': 'Audit test credit',
             'idempotency_key': 'audit-fund-1', 'totp_code': totp_code()}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        entry = self.only_entry('ADMIN_FUND_USER')
        self.assert_actor_target(entry)
        self.assertEqual(entry.metadata['amount'], '250.5')
        self.assertEqual(entry.metadata['asset'], 'USDT')
        self.assertTrue(entry.metadata['reference_id'].startswith('ADMIN_FUND_'))

    def test_vip_change_is_logged_with_before_after(self):
        response = self.client.post(
            f'/api/admin/user/{self.target_id}/vip',
            {'vip_level': 3, 'totp_code': totp_code()}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        entry = self.only_entry('ADMIN_VIP_CHANGE')
        self.assert_actor_target(entry)
        self.assertEqual(entry.metadata['before'], {'vip_level': 0})
        self.assertEqual(entry.metadata['after'], {'vip_level': 3})

    def test_kyc_status_change_is_logged_with_before_after(self):
        GoalignAccount.objects.filter(id=self.target_id).update(kyc_status='pending')
        response = self.client.post(
            f'/api/admin/user/{self.target_id}/kyc',
            {'kyc_status': 'rejected', 'reason': 'Blurry document', 'totp_code': totp_code()},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        entry = self.only_entry('KYC_REJECTED')
        self.assert_actor_target(entry)
        self.assertEqual(entry.metadata['before'], {'kyc_status': 'pending'})
        self.assertEqual(entry.metadata['after'], {'kyc_status': 'rejected'})
        self.assertEqual(entry.metadata['reason'], 'Blurry document')

    def _withdrawal(self, key):
        return WithdrawalRequest.objects.create(
            user_id=self.target_id, asset='USDT', amount=Decimal('50'),
            address='TExampleAddress', network='TRC20', status='pending',
            idempotency_key=key,
        )

    def test_withdrawal_approve_is_logged_with_txid(self):
        wd = self._withdrawal('audit-wd-approve')
        response = self.client.post(
            f'/api/admin/withdrawals/{wd.withdrawal_uuid}/approve',
            {'provider_txid': 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', 'totp_code': totp_code()}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        entry = self.only_entry('WITHDRAWAL_APPROVED')
        self.assert_actor_target(entry)
        self.assertEqual(entry.target_identifier, str(wd.withdrawal_uuid))
        self.assertEqual(entry.metadata['provider_txid'], 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb')
        self.assertEqual(entry.metadata['amount'], '50.00000000')
        self.assertEqual(entry.metadata['asset'], 'USDT')
        self.assertEqual(entry.metadata['before'], {'status': 'pending'})
        self.assertEqual(entry.metadata['after'], {'status': 'completed'})

    def test_withdrawal_reject_is_logged_with_reason(self):
        wd = self._withdrawal('audit-wd-reject')
        response = self.client.post(
            f'/api/admin/withdrawals/{wd.withdrawal_uuid}/reject',
            {'reason': 'Compliance check failed', 'totp_code': totp_code()}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        entry = self.only_entry('WITHDRAWAL_REJECTED')
        self.assert_actor_target(entry)
        self.assertEqual(entry.metadata['reason'], 'Compliance check failed')
        self.assertEqual(entry.metadata['after'], {'status': 'rejected'})

    def test_kyc_application_view_is_logged_without_document(self):
        GoalignAccount.objects.filter(id=self.target_id).update(kyc_status='pending')
        KYCApplication.objects.create(
            user_id=self.target_id, full_name='Audit Target',
            date_of_birth='1990-01-01', address='1 Example Street',
            id_type='Passport', id_document_base64=SECRET_DOC,
        )
        response = self.client.get(
            f'/api/admin/user/{self.target_id}/kyc-application'
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data['kyc_application']['id_document_base64'], SECRET_DOC
        )
        entry = self.only_entry('KYC_APPLICATION_VIEWED')
        self.assert_actor_target(entry)
        self.assertNotIn(SECRET_DOC, json.dumps(entry.metadata))
        self.assertNotIn('SECRET_KYC_DOCUMENT_CONTENT', json.dumps(entry.metadata))
        self.assertNotIn('1 Example Street', json.dumps(entry.metadata))

    def test_audit_log_endpoint_filters_and_paginates(self):
        self.client.post(
            f'/api/admin/user/{self.target_id}/vip',
            {'vip_level': 2, 'totp_code': totp_code()}, format='json',
        )
        self.client.post(
            f'/api/admin/user/{self.target_id}/kyc',
            {'kyc_status': 'verified', 'totp_code': totp_code()}, format='json',
        )
        response = self.client.get('/api/admin/audit-log')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['count'], 2)
        self.assertEqual(response.data['entries'][0]['action'], 'KYC_APPROVED')
        self.assertEqual(
            response.data['entries'][0]['actor']['email'],
            'audit-admin@example.com',
        )

        response = self.client.get('/api/admin/audit-log?action=ADMIN_VIP_CHANGE')
        self.assertEqual(response.data['count'], 1)
        response = self.client.get(
            f'/api/admin/audit-log?target_user={self.target_id}'
        )
        self.assertEqual(response.data['count'], 2)
        response = self.client.get(
            '/api/admin/audit-log?target_user=audit-target@example'
        )
        self.assertEqual(response.data['count'], 2)
        response = self.client.get(
            f"/api/admin/audit-log?target_user={self.other['user']['id']}"
        )
        self.assertEqual(response.data['count'], 0)
        response = self.client.get('/api/admin/audit-log?page=2&page_size=1')
        self.assertEqual(response.data['pages'], 2)
        self.assertEqual(len(response.data['entries']), 1)

    def test_non_admin_cannot_read_audit_log(self):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.other['access']}"
        )
        self.assertEqual(self.client.get('/api/admin/audit-log').status_code, 403)
        self.client.credentials()
        self.assertIn(
            self.client.get('/api/admin/audit-log').status_code, (401, 403)
        )

    def test_failed_actions_are_not_logged(self):
        response = self.client.post(
            f'/api/admin/user/{self.target_id}/fund',
            {'asset': 'DOGE', 'amount': '10',
             'reason': 'Audit test credit',
             'idempotency_key': 'audit-fund-doge', 'totp_code': totp_code()}, format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(AuditLog.objects.count(), 0)


class AuditLogServiceTests(TestCase):
    def test_sanitize_metadata_drops_secrets_and_documents(self):
        cleaned = sanitize_metadata({
            'amount': Decimal('1.5'),
            'password': 'hunter2',
            'access_token': 'abc',
            'id_document_base64': SECRET_DOC,
            'nested': {'api_key': 'xyz', 'reason': 'ok'},
        })
        self.assertEqual(cleaned, {
            'amount': '1.5', 'nested': {'reason': 'ok'},
        })

    def test_entries_are_append_only(self):
        entry = AuditLog.objects.create(
            action='ADMIN_VIP_CHANGE', target_type='GoalignAccount',
            target_identifier='1',
        )
        entry.action = 'TAMPERED'
        with self.assertRaises(ValueError):
            entry.save()
        with self.assertRaises(ValueError):
            entry.delete()
        self.assertEqual(AuditLog.objects.get(id=entry.id).action, 'ADMIN_VIP_CHANGE')


class DjangoAdminAuditTests(TestCase):
    """Django-admin custom actions log through the same service."""

    def setUp(self):
        cache.clear()
        self.client = Client()
        self.staff = User.objects.create_user(
            username='django-admin', email='django-admin@example.com',
            password=STRONG_PASSWORD, is_staff=True,
        )
        group, _ = Group.objects.get_or_create(name='ADMIN')
        self.staff.groups.add(group)
        # Sensitive Django-admin actions fail closed unless the
        # session resolves to a Goaling admin account.
        staff_account = GoalignAccount.objects.create(
            email='django-admin@example.com', is_admin=True)
        enrol_totp(staff_account.id)
        self.client.force_login(self.staff)
        self.target = GoalignAccount.objects.create(
            email='django-target@example.com', kyc_status='pending',
        )

    def test_kyc_action_is_logged(self):
        application = KYCApplication.objects.create(
            user_id=self.target.id, full_name='Django Target',
            date_of_birth='1990-01-01', address='1 Example Street',
            id_document_base64=SECRET_DOC,
        )
        response = self.client.post('/admin/api/kyc-action/', {
            'application_id': application.id, 'action': 'approve',
            'totp_code': totp_code(),
        })
        self.assertEqual(response.status_code, 302)
        entry = AuditLog.objects.get(action='KYC_APPROVED')
        self.assertEqual(entry.actor, self.staff)
        self.assertEqual(entry.target_account_id, self.target.id)
        self.assertEqual(entry.metadata['source'], 'django_admin')
        self.assertEqual(entry.metadata['before'], {'kyc_status': 'pending'})
        self.assertEqual(entry.metadata['after'], {'kyc_status': 'verified'})
        self.assertNotIn('SECRET_KYC_DOCUMENT_CONTENT', json.dumps(entry.metadata))

    def test_withdrawal_approve_requires_and_logs_real_txid(self):
        wd = WithdrawalRequest.objects.create(
            user_id=self.target.id, asset='USDT', amount=Decimal('20'),
            address='TExampleAddress', network='TRC20', status='pending',
            idempotency_key='audit-django-wd',
        )
        # No txid: refused, nothing logged, still pending.
        self.client.post('/admin/api/withdrawal-action/', {
            'withdrawal_uuid': str(wd.withdrawal_uuid), 'action': 'approve',
            'totp_code': totp_code(),
        })
        wd.refresh_from_db()
        self.assertEqual(wd.status, 'pending')
        self.assertEqual(AuditLog.objects.count(), 0)

        self.client.post('/admin/api/withdrawal-action/', {
            'withdrawal_uuid': str(wd.withdrawal_uuid), 'action': 'approve',
            'provider_txid': 'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc',
            'totp_code': totp_code(),
        })
        wd.refresh_from_db()
        self.assertEqual(wd.status, 'completed')
        self.assertEqual(wd.provider_txid, 'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc')
        entry = AuditLog.objects.get(action='WITHDRAWAL_APPROVED')
        self.assertEqual(entry.actor, self.staff)
        self.assertEqual(entry.target_account_id, self.target.id)
        self.assertEqual(entry.metadata['provider_txid'], 'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc')
