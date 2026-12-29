"""Staff/superadmin password reset by email (accounts/password-reset/).

The Django admin site only provides password change for signed-in
users; these routes let a locked-out operator set a new password from
an emailed link.
"""
import re

from django.contrib.auth import authenticate, get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

User = get_user_model()


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class AdminPasswordResetTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username='gadwaytech',
            email='admin@goaling.us',
            password='Old-Operator-Pass-1',
            is_staff=True,
            is_superuser=True,
        )

    def test_reset_page_loads(self):
        response = self.client.get(reverse('password_reset'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Reset Password')

    def test_post_email_sends_link_with_uid_and_token(self):
        response = self.client.post(
            reverse('password_reset'), {'email': 'admin@goaling.us'})
        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ['admin@goaling.us'])
        self.assertIn('password reset', message.subject.lower())
        match = re.search(
            r'/accounts/reset/([^/\s]+)/([^/\s]+)/', message.body)
        self.assertIsNotNone(match, message.body)

    def test_shared_mailbox_emails_only_staff_link(self):
        # The regular admin shares the superadmin mailbox. The reset
        # flow must email exactly one link, for the staff account, and
        # that link must not reset the non-staff admin password.
        User.objects.create_user(
            username='admin@goaling.us',
            email='admin@goaling.us',
            password='Regular-Admin-Pass-1',
            is_staff=False,
            is_superuser=False,
        )
        response = self.client.post(
            reverse('password_reset'), {'email': 'admin@goaling.us'})
        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(
            r'(/accounts/reset/[^/\s]+/[^/\s]+/)', mail.outbox[0].body)
        self.assertIsNotNone(match)
        response = self.client.get(match.group(1), follow=True)
        confirm_url = response.redirect_chain[-1][0]
        response = self.client.post(confirm_url, {
            'new_password1': 'New-Operator-Pass-9',
            'new_password2': 'New-Operator-Pass-9',
        })
        self.assertRedirects(response, reverse('password_reset_complete'))
        self.assertIsNotNone(authenticate(
            username='gadwaytech', password='New-Operator-Pass-9'))
        # Non-staff admin password is untouched.
        self.assertIsNotNone(authenticate(
            username='admin@goaling.us',
            password='Regular-Admin-Pass-1'))
        self.assertIsNone(authenticate(
            username='admin@goaling.us',
            password='New-Operator-Pass-9'))

    def test_unknown_email_sends_nothing_but_redirects(self):
        response = self.client.post(
            reverse('password_reset'), {'email': 'nobody@example.com'})
        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 0)

    def test_confirm_link_sets_new_password(self):
        self.client.post(
            reverse('password_reset'), {'email': 'admin@goaling.us'})
        match = re.search(
            r'(/accounts/reset/[^/\s]+/[^/\s]+/)', mail.outbox[0].body)
        self.assertIsNotNone(match)
        # First GET swaps the token for a session marker and redirects
        # to the set-password form.
        response = self.client.get(match.group(1), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Set New Password')
        confirm_url = response.redirect_chain[-1][0]
        response = self.client.post(confirm_url, {
            'new_password1': 'New-Operator-Pass-9',
            'new_password2': 'New-Operator-Pass-9',
        })
        self.assertRedirects(response, reverse('password_reset_complete'))
        self.assertIsNotNone(authenticate(
            username='gadwaytech', password='New-Operator-Pass-9'))
        self.assertIsNone(authenticate(
            username='gadwaytech', password='Old-Operator-Pass-1'))

    def test_invalid_token_rejected(self):
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        uid = urlsafe_base64_encode(force_bytes(self.staff.pk))
        url = reverse('password_reset_confirm',
                      kwargs={'uidb64': uid, 'token': 'invalid-token'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Link Expired')
        # Posting to the invalid link must not change the password.
        self.client.post(url, {
            'new_password1': 'Attacker-Pass-123',
            'new_password2': 'Attacker-Pass-123',
        })
        self.assertIsNone(authenticate(
            username='gadwaytech', password='Attacker-Pass-123'))
        self.assertIsNotNone(authenticate(
            username='gadwaytech', password='Old-Operator-Pass-1'))
