"""Destination-based OTP rate limiting (owner spec 2026-12-30).

Max 3 dispatches per normalized destination per rolling 60 minutes,
regardless of IP, account, session or purpose; blocked requests
never reach the email provider.
"""
import os
import threading
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.models import AccountSecurity, OtpDispatchEvent
from apps.authentication.otp_rate_limit import (
    CHANNEL_EMAIL, CHANNEL_PHONE, OtpRateLimited, normalize_email,
    normalize_phone_e164, reserve_otp_dispatch,
)
from apps.authentication.verification import (
    PURPOSE_EMAIL_VERIFY, PURPOSE_PASSWORD_RESET, issue_and_send_otp,
)
from apps.authentication.models import GoalignAccount

STRONG_PASSWORD = 'Str0ng!Passw0rd-42'


def _register(client, email):
    return client.post(
        '/api/auth/register',
        {'email': email, 'password': STRONG_PASSWORD}, format='json')


def _backdate_cooldowns(email):
    past = timezone.now() - timedelta(minutes=2)
    AccountSecurity.objects.filter(account__email=email).update(
        email_verify_otp_last_sent_at=past,
        password_reset_otp_last_sent_at=past)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OtpRateLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []
        self.client = APIClient()

    # ------------------------------------------------------ unit level
    def test_normalize_email_variants(self):
        self.assertEqual(normalize_email('  User@Example.COM '),
                         'user@example.com')
        # Plus-addressing is not stripped.
        self.assertEqual(normalize_email('user+tag@example.com'),
                         'user+tag@example.com')

    def test_normalize_phone_e164_variants(self):
        expected = '+2348012345678'
        for raw in ('+234 801 234 5678', '+234-801-234-5678',
                    '002348012345678', '+234 (801) 234.5678'):
            self.assertEqual(normalize_phone_e164(raw), expected)
        self.assertEqual(
            normalize_phone_e164('08012345678', default_country_code='234'),
            expected)
        for bad in ('8012345678', '+0123', 'not-a-number', '+234abc'):
            with self.assertRaises(ValueError):
                normalize_phone_e164(bad)

    def test_first_three_allowed_fourth_blocked_with_retry_after(self):
        for _ in range(3):
            reserve_otp_dispatch(
                CHANNEL_EMAIL, 'victim@example.com', PURPOSE_EMAIL_VERIFY)
        with self.assertRaises(OtpRateLimited) as ctx:
            reserve_otp_dispatch(
                CHANNEL_EMAIL, 'victim@example.com', PURPOSE_EMAIL_VERIFY)
        self.assertEqual(ctx.exception.code, 'OTP_DESTINATION_RATE_LIMIT')
        self.assertGreater(ctx.exception.retry_after, 3500)
        self.assertLessEqual(ctx.exception.retry_after, 3600)

    def test_phone_format_variants_share_one_counter(self):
        for raw in ('+234 801 234 5678', '002348012345678',
                    '+234-801-234-5678'):
            reserve_otp_dispatch(CHANNEL_PHONE, raw, 'sms_otp')
        with self.assertRaises(OtpRateLimited) as ctx:
            reserve_otp_dispatch(
                CHANNEL_PHONE, '+234 (801) 234.5678', 'sms_otp')
        self.assertEqual(ctx.exception.code, 'OTP_PHONE_RATE_LIMIT')
        self.assertEqual(
            ctx.exception.message,
            'Too many verification requests for this phone number. '
            'Please try again later.')

    def test_cross_purpose_and_account_share_counter(self):
        # Same destination, three different purposes/accounts: the
        # fourth dispatch is blocked whoever asks.
        reserve_otp_dispatch(
            CHANNEL_EMAIL, 'shared@example.com', PURPOSE_EMAIL_VERIFY,
            ip='1.1.1.1')
        reserve_otp_dispatch(
            CHANNEL_EMAIL, 'SHARED@example.com', PURPOSE_PASSWORD_RESET,
            ip='2.2.2.2')
        reserve_otp_dispatch(
            CHANNEL_EMAIL, ' shared@example.com ', 'staff_password_reset',
            ip='3.3.3.3')
        with self.assertRaises(OtpRateLimited):
            reserve_otp_dispatch(
                CHANNEL_EMAIL, 'shared@example.com', PURPOSE_EMAIL_VERIFY,
                ip='4.4.4.4')

    def test_expired_requests_release_capacity(self):
        for _ in range(3):
            reserve_otp_dispatch(
                CHANNEL_EMAIL, 'old@example.com', PURPOSE_EMAIL_VERIFY)
        OtpDispatchEvent.objects.all().update(
            created_at=timezone.now() - timedelta(minutes=61))
        reserve_otp_dispatch(
            CHANNEL_EMAIL, 'old@example.com', PURPOSE_EMAIL_VERIFY)

    def test_retry_after_from_oldest_in_window(self):
        reserve_otp_dispatch(
            CHANNEL_EMAIL, 'retry@example.com', PURPOSE_EMAIL_VERIFY)
        OtpDispatchEvent.objects.all().update(
            created_at=timezone.now() - timedelta(minutes=30))
        reserve_otp_dispatch(
            CHANNEL_EMAIL, 'retry@example.com', PURPOSE_EMAIL_VERIFY)
        reserve_otp_dispatch(
            CHANNEL_EMAIL, 'retry@example.com', PURPOSE_EMAIL_VERIFY)
        with self.assertRaises(OtpRateLimited) as ctx:
            reserve_otp_dispatch(
                CHANNEL_EMAIL, 'retry@example.com', PURPOSE_EMAIL_VERIFY)
        self.assertGreater(ctx.exception.retry_after, 1700)
        self.assertLessEqual(ctx.exception.retry_after, 1800)

    def test_global_cap(self):
        with mock.patch.dict(os.environ, {'OTP_GLOBAL_HOURLY_LIMIT': '2'}):
            reserve_otp_dispatch(
                CHANNEL_EMAIL, 'a@example.com', PURPOSE_EMAIL_VERIFY)
            reserve_otp_dispatch(
                CHANNEL_EMAIL, 'b@example.com', PURPOSE_EMAIL_VERIFY)
            with self.assertRaises(OtpRateLimited) as ctx:
                reserve_otp_dispatch(
                    CHANNEL_EMAIL, 'c@example.com', PURPOSE_EMAIL_VERIFY)
            self.assertEqual(ctx.exception.code, 'OTP_GLOBAL_RATE_LIMIT')

    def test_destination_stored_hashed_only(self):
        reserve_otp_dispatch(
            CHANNEL_EMAIL, 'secret@example.com', PURPOSE_EMAIL_VERIFY,
            ip='9.9.9.9')
        event = OtpDispatchEvent.objects.get()
        self.assertNotIn('secret', event.identifier_hash)
        self.assertNotIn('9.9.9.9', event.ip_hash)
        self.assertEqual(len(event.identifier_hash), 64)

    # ---------------------------------------------------- endpoint level
    def test_forgot_cross_ip_blocked_and_no_email_sent(self):
        _register(self.client, 'crossip@example.com')  # dispatch 1
        self.assertEqual(len(mail.outbox), 1)
        for ip in ('1.1.1.1', '2.2.2.2'):  # dispatches 2 and 3
            _backdate_cooldowns('crossip@example.com')
            cache.clear()
            response = self.client.post(
                '/api/auth/password/forgot',
                {'email': 'CrossIP@example.com'}, format='json',
                REMOTE_ADDR=ip)
            self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(mail.outbox), 3)
        _backdate_cooldowns('crossip@example.com')
        cache.clear()
        response = self.client.post(
            '/api/auth/password/forgot',
            {'email': 'crossip@example.com'}, format='json',
            REMOTE_ADDR='3.3.3.3')  # rotating IP does not bypass
        self.assertEqual(response.status_code, 429, response.data)
        self.assertFalse(response.data['success'])
        self.assertEqual(
            response.data['code'], 'OTP_DESTINATION_RATE_LIMIT')
        self.assertGreater(response.data['retry_after'], 0)
        self.assertEqual(
            response.headers.get('Retry-After'),
            str(response.data['retry_after']))
        # Blocked request never reached the provider.
        self.assertEqual(len(mail.outbox), 3)

    def test_forgot_unknown_email_uniform_429(self):
        for _ in range(3):
            cache.clear()
            response = self.client.post(
                '/api/auth/password/forgot',
                {'email': 'ghost@example.com'}, format='json')
            self.assertEqual(response.status_code, 200)
        cache.clear()
        response = self.client.post(
            '/api/auth/password/forgot',
            {'email': 'ghost@example.com'}, format='json')
        self.assertEqual(response.status_code, 429)
        self.assertEqual(len(mail.outbox), 0)

    def test_blocked_issue_never_calls_provider(self):
        _register(self.client, 'provider@example.com')
        account = GoalignAccount.objects.get(email='provider@example.com')
        with mock.patch(
                'apps.authentication.verification._send_email',
                return_value=True) as send:
            for _ in range(2):
                _backdate_cooldowns('provider@example.com')
                self.assertTrue(issue_and_send_otp(
                    account, PURPOSE_PASSWORD_RESET))
            _backdate_cooldowns('provider@example.com')
            with self.assertRaises(OtpRateLimited):
                issue_and_send_otp(account, PURPOSE_PASSWORD_RESET)
            self.assertEqual(send.call_count, 2)

    def test_failed_send_releases_quota(self):
        _register(self.client, 'flaky@example.com')  # dispatch 1
        account = GoalignAccount.objects.get(email='flaky@example.com')
        _backdate_cooldowns('flaky@example.com')
        with mock.patch(
                'apps.authentication.verification._send_email',
                return_value=False):
            self.assertIsNone(issue_and_send_otp(
                account, PURPOSE_PASSWORD_RESET))
        # Failure refunded: two more real dispatches fit (total 3).
        for _ in range(2):
            _backdate_cooldowns('flaky@example.com')
            self.assertTrue(issue_and_send_otp(
                account, PURPOSE_PASSWORD_RESET))
        _backdate_cooldowns('flaky@example.com')
        with self.assertRaises(OtpRateLimited):
            issue_and_send_otp(account, PURPOSE_PASSWORD_RESET)

    def test_cooldown_suppression_does_not_burn_quota(self):
        _register(self.client, 'cool@example.com')  # dispatch 1
        account = GoalignAccount.objects.get(email='cool@example.com')
        # Immediate resend is cooldown-suppressed, no quota burned.
        self.assertFalse(issue_and_send_otp(
            account, PURPOSE_EMAIL_VERIFY))
        self.assertEqual(OtpDispatchEvent.objects.count(), 1)

    def test_staff_password_reset_limited(self):
        User.objects.create_user(
            username='gadwaytech', email='admin@goaling.us',
            password='<redacted>', is_staff=True, is_superuser=True)
        for _ in range(3):
            response = self.client.post(
                reverse('password_reset'), {'email': 'admin@goaling.us'})
            self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 3)
        response = self.client.post(
            reverse('password_reset'), {'email': 'ADMIN@goaling.us'})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(
            response.json()['code'], 'OTP_DESTINATION_RATE_LIMIT')
        self.assertIn('Retry-After', response.headers)
        self.assertEqual(len(mail.outbox), 3)

    def test_register_rate_limited_flag_honest(self):
        for _ in range(3):
            reserve_otp_dispatch(
                CHANNEL_EMAIL, 'newuser@example.com',
                PURPOSE_PASSWORD_RESET)
        response = _register(self.client, 'newuser@example.com')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(response.data['verification_email_sent'])
        self.assertEqual(
            response.data['verification_email_code'],
            'OTP_DESTINATION_RATE_LIMIT')
        self.assertGreater(
            response.data['verification_email_retry_after'], 0)
        self.assertEqual(len(mail.outbox), 0)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OtpRateLimitConcurrencyTests(TransactionTestCase):
    def test_concurrent_requests_cannot_exceed_limit(self):
        results = []
        barrier = threading.Barrier(10)

        def attempt():
            try:
                barrier.wait(timeout=10)
                reserve_otp_dispatch(
                    CHANNEL_EMAIL, 'race@example.com',
                    PURPOSE_EMAIL_VERIFY)
                results.append('allowed')
            except OtpRateLimited:
                results.append('blocked')
            finally:
                connection.close()

        threads = [threading.Thread(target=attempt) for _ in range(10)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(results.count('allowed'), 3, results)
        self.assertEqual(results.count('blocked'), 7, results)
        self.assertEqual(OtpDispatchEvent.objects.count(), 3)
