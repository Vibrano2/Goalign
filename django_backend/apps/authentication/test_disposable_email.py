"""Disposable-email signup block: register only, local CC0 list."""
import os
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from apps.authentication.disposable_email import (
    blocklist_size, is_disposable_email)

STRONG = 'Str0ng!Passw0rd42'


class DisposableDomainTests(SimpleTestCase):
    def test_vendored_list_loaded(self):
        self.assertGreater(blocklist_size(), 12000)

    def test_exact_and_subdomain_match(self):
        self.assertTrue(is_disposable_email('a@mailinator.com'))
        self.assertTrue(is_disposable_email('a@inbox.mailinator.com'))
        self.assertTrue(is_disposable_email('A@MAILINATOR.COM'))

    def test_lookalike_and_normal_domains_allowed(self):
        self.assertFalse(is_disposable_email('a@xmailinator.com'))
        self.assertFalse(is_disposable_email('a@gmail.com'))
        self.assertFalse(is_disposable_email('a@example.com'))
        self.assertFalse(is_disposable_email('not-an-email'))

    def test_allowlist_and_disable_override(self):
        with patch.dict(os.environ, {
                'DISPOSABLE_EMAIL_ALLOWLIST': 'mailinator.com'}):
            self.assertFalse(is_disposable_email('a@mailinator.com'))
            self.assertFalse(
                is_disposable_email('a@inbox.mailinator.com'))
        with patch.dict(os.environ, {
                'DISPOSABLE_EMAIL_BLOCK_ENABLED': 'false'}):
            self.assertFalse(is_disposable_email('a@mailinator.com'))


class DisposableRegisterTests(TestCase):
    def test_register_rejects_disposable(self):
        response = self.client.post(
            '/api/auth/register',
            data={'email': 'throwaway@mailinator.com',
                  'password': STRONG,
                  'display_name': 'Throw Away'},
            content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data.get('code'), 'DISPOSABLE_EMAIL')
        self.assertIn('permanent email', response.data['error'])

    def test_register_allows_normal_domain(self):
        with patch('apps.authentication.views.issue_and_send_otp',
                   return_value=True):
            response = self.client.post(
                '/api/auth/register',
                data={'email': 'real.person@example.com',
                      'password': STRONG,
                      'display_name': 'Real Person'},
                content_type='application/json')
        self.assertEqual(response.status_code, 201)

    def test_login_not_blocked_by_disposable_check(self):
        # Existing disposable-domain accounts can still sign in:
        # the block is register-only, login returns credential
        # errors, never DISPOSABLE_EMAIL.
        response = self.client.post(
            '/api/auth/login',
            data={'email': 'throwaway@mailinator.com',
                  'password': STRONG},
            content_type='application/json')
        self.assertNotEqual(response.data.get('code'),
                            'DISPOSABLE_EMAIL')
