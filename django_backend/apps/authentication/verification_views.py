"""API views for email OTP verification and TOTP 2FA (users & admins)."""
import hmac

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .identity import require_own_account
from .models import GoalignAccount
from .verification import (
    build_otpauth_uri,
    generate_totp_secret,
    get_or_create_security,
    send_email_otp,
    serialize_security,
    verify_totp_code,
)


class SecurityStatusView(APIView):
    """GET /api/auth/security."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        sec = get_or_create_security(account)
        return Response(serialize_security(sec, account))


class SendEmailOtpView(APIView):
    """POST /api/auth/email/send-otp."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        sec = get_or_create_security(account)
        if sec.email_verified:
            return Response({
                'message': 'Email is already verified.',
                'security': serialize_security(sec, account),
            })
        code = send_email_otp(account)
        body = {'message': f'Verification code sent to {account.email}.'}
        if settings.DEBUG:
            body['dev_otp'] = code
        return Response(body)


class VerifyEmailOtpView(APIView):
    """POST /api/auth/email/verify-otp {code}."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        code = str(request.data.get('code') or '').strip()
        if len(code) != 6 or not code.isdigit():
            return Response({'error': 'Enter a valid 6-digit code.'}, status=status.HTTP_400_BAD_REQUEST)
        sec = get_or_create_security(account)
        if sec.email_verified:
            return Response({'message': 'Email is already verified.', 'security': serialize_security(sec, account)})
        if not sec.email_otp_code or not sec.email_otp_expires_at:
            return Response({'error': 'Request a verification code first.'}, status=status.HTTP_400_BAD_REQUEST)
        if timezone.now() > sec.email_otp_expires_at:
            return Response({'error': 'Code expired. Please request a new one.'}, status=status.HTTP_400_BAD_REQUEST)
        if not hmac.compare_digest(sec.email_otp_code, code):
            return Response({'error': 'Invalid verification code.'}, status=status.HTTP_400_BAD_REQUEST)

        sec.email_verified = True
        sec.email_verified_at = timezone.now()
        sec.email_otp_code = ''
        sec.email_otp_expires_at = None
        sec.save(update_fields=[
            'email_verified', 'email_verified_at',
            'email_otp_code', 'email_otp_expires_at', 'updated_at',
        ])
        return Response({
            'message': 'Email verified successfully.',
            'security': serialize_security(sec, account),
        })


class TwoFactorSetupView(APIView):
    """POST /api/auth/2fa/setup -> {secret, otpauth_uri}."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        sec = get_or_create_security(account)
        if not sec.totp_secret:
            sec.totp_secret = generate_totp_secret()
            sec.save(update_fields=['totp_secret', 'updated_at'])
        return Response({
            'secret': sec.totp_secret,
            'otpauth_uri': build_otpauth_uri(account.email, sec.totp_secret),
            'totp_enabled': bool(sec.totp_enabled),
        })


class TwoFactorEnableView(APIView):
    """POST /api/auth/2fa/enable {code}."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        sec = get_or_create_security(account)
        code = str(request.data.get('code') or '').strip()
        if not sec.totp_secret:
            return Response({'error': 'Run 2FA setup first.'}, status=status.HTTP_400_BAD_REQUEST)
        if not verify_totp_code(sec.totp_secret, code):
            return Response({'error': 'Invalid 6-digit authenticator code.'}, status=status.HTTP_400_BAD_REQUEST)

        sec.totp_enabled = True
        sec.totp_enabled_at = timezone.now()
        sec.save(update_fields=['totp_enabled', 'totp_enabled_at', 'updated_at'])
        return Response({
            'message': 'Two-factor authentication enabled.',
            'security': serialize_security(sec, account),
        })


class TwoFactorDisableView(APIView):
    """POST /api/auth/2fa/disable {code}."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        sec = get_or_create_security(account)
        code = str(request.data.get('code') or '').strip()
        if not sec.totp_enabled:
            return Response({'message': '2FA is already disabled.', 'security': serialize_security(sec, account)})
        if not verify_totp_code(sec.totp_secret, code):
            return Response({'error': 'Enter a valid 6-digit code to disable 2FA.'}, status=status.HTTP_400_BAD_REQUEST)

        sec.totp_enabled = False
        sec.totp_secret = ''
        sec.totp_enabled_at = None
        sec.save(update_fields=['totp_enabled', 'totp_secret', 'totp_enabled_at', 'updated_at'])
        return Response({
            'message': 'Two-factor authentication disabled.',
            'security': serialize_security(sec, account),
        })


class ForgotPasswordView(APIView):
    """POST /api/auth/password/forgot {email}."""

    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get('email') or '').strip().lower()
        if not email or '@' not in email:
            return Response({'error': 'Enter a valid email address.'}, status=status.HTTP_400_BAD_REQUEST)
        account = GoalignAccount.objects.filter(email__iexact=email).first()
        body = {'message': 'If that email exists, a 6-digit reset code has been sent.'}
        if account:
            code = send_email_otp(account)
            if settings.DEBUG:
                body['dev_otp'] = code
        return Response(body)


class ResetPasswordView(APIView):
    """POST /api/auth/password/reset {email, code, new_password}."""

    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get('email') or '').strip().lower()
        code = str(request.data.get('code') or '').strip()
        new_password = str(request.data.get('new_password') or '')

        if not email or '@' not in email:
            return Response({'error': 'Enter a valid email address.'}, status=status.HTTP_400_BAD_REQUEST)
        if len(code) != 6 or not code.isdigit():
            return Response({'error': 'Enter a valid 6-digit reset code.'}, status=status.HTTP_400_BAD_REQUEST)
        if len(new_password) < 8:
            return Response({'error': 'New password must be at least 8 characters.'}, status=status.HTTP_400_BAD_REQUEST)

        account = GoalignAccount.objects.filter(email__iexact=email).first()
        if not account:
            return Response({'error': 'Invalid email or reset code.'}, status=status.HTTP_400_BAD_REQUEST)

        sec = get_or_create_security(account)
        if not sec.email_otp_code or not sec.email_otp_expires_at:
            return Response({'error': 'Request a reset code first.'}, status=status.HTTP_400_BAD_REQUEST)
        if timezone.now() > sec.email_otp_expires_at:
            return Response({'error': 'Reset code expired. Request a new one.'}, status=status.HTTP_400_BAD_REQUEST)
        if not hmac.compare_digest(sec.email_otp_code, code):
            return Response({'error': 'Invalid reset code.'}, status=status.HTTP_400_BAD_REQUEST)

        account.password_hash = make_password(new_password)
        account.save(update_fields=['password_hash', 'updated_at'])

        dj_user = User.objects.filter(username__iexact=account.email).first() or User.objects.filter(email__iexact=account.email).first()
        if dj_user:
            dj_user.set_password(new_password)
            dj_user.save(update_fields=['password'])

        sec.email_otp_code = ''
        sec.email_otp_expires_at = None
        sec.save(update_fields=['email_otp_code', 'email_otp_expires_at', 'updated_at'])

        return Response({'message': 'Password reset successfully. You can now sign in.'})
