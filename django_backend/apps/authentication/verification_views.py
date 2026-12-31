"""API views for email OTP verification, TOTP 2FA and password reset.

Audit v2 C1/H1/H2/H3/M5/M6: every credential-adjacent endpoint is
throttled per IP (anon) or per user (authenticated), OTP guesses are
attempt-limited per account in verification.py, responses do not
enumerate accounts, and no code is ever returned in an API response.
"""
import logging

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.views import PasswordResetView
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .forms import StaffPasswordResetForm
from .identity import require_own_account
from .models import AccountSecurity, GoalignAccount, GoalignProfile
from .otp_rate_limit import (
    CHANNEL_EMAIL, OtpRateLimited, reserve_otp_dispatch,
)
from .verification import (
    PURPOSE_EMAIL_VERIFY,
    PURPOSE_PASSWORD_RESET,
    build_otpauth_uri,
    check_otp_locked,
    check_totp,
    consume_otp,
    dummy_otp_work,
    generate_totp_secret,
    get_or_create_security,
    issue_and_send_otp,
    notify_password_changed,
    revoke_all_refresh_tokens,
    serialize_security,
    username_for_email,
)

logger = logging.getLogger(__name__)


def _client_ip(request):
    return request.META.get('REMOTE_ADDR')


def _rate_limited_response(exc):
    """Spec 429 shape plus Retry-After header (and error alias the
    existing frontend reads)."""
    response = Response(
        {**exc.as_dict(), 'error': exc.message},
        status=status.HTTP_429_TOO_MANY_REQUESTS)
    response['Retry-After'] = str(exc.retry_after)
    return response


class PasswordResetThrottle(AnonRateThrottle):
    """Per-IP throttle for forgot/reset (scope in settings rates)."""
    scope = 'password_reset'


class OtpSendThrottle(UserRateThrottle):
    scope = 'otp_send'


class OtpVerifyThrottle(UserRateThrottle):
    scope = 'otp_verify'


class TwoFactorThrottle(UserRateThrottle):
    scope = 'two_factor'


class TwoFactorDisableThrottle(UserRateThrottle):
    scope = 'two_factor_disable'


def _password_ok(request, supplied):
    """Step-up: the caller must re-enter their current password."""
    return bool(
        isinstance(supplied, str) and supplied
        and request.user.check_password(supplied)
    )


_PASSWORD_ERROR = Response(
    {'error': 'Enter your current password to continue.'},
    status=status.HTTP_403_FORBIDDEN,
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
    throttle_classes = [OtpSendThrottle]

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
        try:
            result = issue_and_send_otp(
                account, PURPOSE_EMAIL_VERIFY, ip=_client_ip(request))
        except OtpRateLimited as exc:
            return _rate_limited_response(exc)
        if result is None:
            return Response(
                {'error': 'We could not send the verification email. '
                          'Please try again in a moment.'},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        if not result:
            return Response(
                {'error': 'A verification code was sent recently. '
                          'Wait a minute before requesting another.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        return Response(
            {'message': f'Verification code sent to {account.email}.'})


class VerifyEmailOtpView(APIView):
    """POST /api/auth/email/verify-otp {code}."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [OtpVerifyThrottle]

    def post(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        sec = get_or_create_security(account)
        if sec.email_verified:
            return Response({'message': 'Email is already verified.',
                             'security': serialize_security(sec, account)})
        code = str(request.data.get('code') or '').strip()
        if not consume_otp(account, PURPOSE_EMAIL_VERIFY, code):
            return Response(
                {'error': 'Invalid or expired verification code. '
                          'Request a new one if this keeps failing.'},
                status=status.HTTP_400_BAD_REQUEST)
        sec.refresh_from_db()
        sec.email_verified = True
        sec.email_verified_at = timezone.now()
        sec.save(update_fields=['email_verified', 'email_verified_at',
                                'updated_at'])
        return Response({
            'message': 'Email verified successfully.',
            'security': serialize_security(sec, account),
        })


class TwoFactorSetupView(APIView):
    """POST /api/auth/2fa/setup {password, code?} -> {secret, otpauth_uri}.

    Requires the current password. When 2FA is already enabled this is
    a re-setup: it additionally requires a valid current TOTP code and
    issues a NEW pending secret; the existing secret is never
    re-disclosed and stays active until enable succeeds.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [TwoFactorThrottle]

    def post(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        if not _password_ok(request, request.data.get('password')):
            return _PASSWORD_ERROR
        get_or_create_security(account)
        with transaction.atomic():
            sec = (AccountSecurity.objects.select_for_update()
                   .get(account=account))
            if sec.totp_enabled:
                code = request.data.get('code') or request.data.get('totp_code')
                if not check_totp(sec, code):
                    return Response(
                        {'error': '2FA is already enabled. Enter a '
                                  'current authenticator code to '
                                  'replace it.'},
                        status=status.HTTP_403_FORBIDDEN)
            secret = generate_totp_secret()
            sec.totp_pending_secret = secret
            sec.save(update_fields=['totp_pending_secret', 'updated_at'])
        return Response({
            'secret': secret,
            'otpauth_uri': build_otpauth_uri(account.email, secret),
            'totp_enabled': bool(sec.totp_enabled),
        })


class TwoFactorEnableView(APIView):
    """POST /api/auth/2fa/enable {password, code}.

    Requires the current password plus a valid code from the pending
    secret issued by setup.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [TwoFactorThrottle]

    def post(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        if not _password_ok(request, request.data.get('password')):
            return _PASSWORD_ERROR
        get_or_create_security(account)
        with transaction.atomic():
            sec = (AccountSecurity.objects.select_for_update()
                   .get(account=account))
            if not sec.totp_pending_secret:
                return Response(
                    {'error': 'Run 2FA setup first.'},
                    status=status.HTTP_400_BAD_REQUEST)
            code = request.data.get('code') or request.data.get('totp_code')
            if not check_totp(sec, code, secret=sec.totp_pending_secret):
                return Response(
                    {'error': 'Invalid 6-digit authenticator code.'},
                    status=status.HTTP_400_BAD_REQUEST)
            sec.totp_secret = sec.totp_pending_secret
            sec.totp_pending_secret = ''
            sec.totp_enabled = True
            sec.totp_enabled_at = timezone.now()
            sec.save(update_fields=[
                'totp_secret', 'totp_pending_secret', 'totp_enabled',
                'totp_enabled_at', 'updated_at'])
        return Response({
            'message': 'Two-factor authentication enabled.',
            'security': serialize_security(sec, account),
        })


class TwoFactorDisableView(APIView):
    """POST /api/auth/2fa/disable {password, code}.

    Requires the current password AND a valid current TOTP code;
    throttled per user and failure-counted per account.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [TwoFactorDisableThrottle]

    def post(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        if not _password_ok(request, request.data.get('password')):
            return _PASSWORD_ERROR
        get_or_create_security(account)
        with transaction.atomic():
            sec = (AccountSecurity.objects.select_for_update()
                   .get(account=account))
            if not sec.totp_enabled:
                return Response({
                    'message': '2FA is already disabled.',
                    'security': serialize_security(sec, account)})
            code = request.data.get('code') or request.data.get('totp_code')
            if not check_totp(sec, code):
                return Response(
                    {'error': 'Enter a valid 6-digit code to disable 2FA.'},
                    status=status.HTTP_400_BAD_REQUEST)
            sec.totp_enabled = False
            sec.totp_secret = ''
            sec.totp_pending_secret = ''
            sec.totp_enabled_at = None
            sec.save(update_fields=[
                'totp_enabled', 'totp_secret', 'totp_pending_secret',
                'totp_enabled_at', 'updated_at'])
        return Response({
            'message': 'Two-factor authentication disabled.',
            'security': serialize_security(sec, account),
        })


class ChangePasswordView(APIView):
    """POST /api/auth/password/change {current_password, new_password,
    totp_code?}. Authenticated; revokes all refresh tokens and returns
    a fresh token pair for this session."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [TwoFactorThrottle]

    def post(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        current = request.data.get('current_password')
        new_password = request.data.get('new_password')
        if not _password_ok(request, current):
            return Response(
                {'error': 'Current password is incorrect.'},
                status=status.HTTP_403_FORBIDDEN)
        if not isinstance(new_password, str) or not new_password:
            return Response({'error': 'New password is required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_password(new_password, user=request.user)
        except ValidationError as exc:
            return Response({'error': ' '.join(exc.messages)},
                            status=status.HTTP_400_BAD_REQUEST)
        sec = get_or_create_security(account)
        if sec.totp_enabled:
            with transaction.atomic():
                locked = (AccountSecurity.objects.select_for_update()
                          .get(account=account))
                ok = check_totp(
                    locked,
                    request.data.get('totp_code')
                    or request.data.get('code'))
            if not ok:
                return Response(
                    {'error': 'Enter a valid authenticator code to '
                              'change your password.',
                     'code': 'totp_required'},
                    status=status.HTTP_403_FORBIDDEN)
        with transaction.atomic():
            request.user.set_password(new_password)
            request.user.save(update_fields=['password'])
            account.password_hash = make_password(new_password)
            account.save(update_fields=['password_hash', 'updated_at'])
            revoke_all_refresh_tokens(request.user)
            refresh = RefreshToken.for_user(request.user)
            transaction.on_commit(
                lambda: notify_password_changed(account))
        return Response({
            'message': 'Password changed. Other sessions were signed out.',
            'access': str(refresh.access_token),
            'refresh': str(refresh),
        })


_FORGOT_MESSAGE = 'If that email exists, a 6-digit reset code has been sent.'
_RESET_GENERIC_ERROR = 'Invalid email or reset code.'


class ForgotPasswordView(APIView):
    """POST /api/auth/password/forgot {email}.

    Always returns the same response whether or not the account
    exists (and whether a code was actually re-issued or suppressed
    by the resend cooldown).
    """

    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetThrottle]

    def post(self, request):
        email = str(request.data.get('email') or '').strip().lower()
        account = None
        if email and '@' in email:
            account = GoalignAccount.objects.filter(
                email__iexact=email).first()
        try:
            if account:
                issue_and_send_otp(
                    account, PURPOSE_PASSWORD_RESET,
                    ip=_client_ip(request))
            elif email and '@' in email:
                # Reserve against the destination even when no account
                # exists, so the 429 behaviour is identical either
                # way and cannot enumerate accounts. Invalid formats
                # raise ValidationError and fall through generic.
                reserve_otp_dispatch(
                    CHANNEL_EMAIL, email, PURPOSE_PASSWORD_RESET,
                    ip=_client_ip(request))
                dummy_otp_work()
            else:
                dummy_otp_work()
        except OtpRateLimited as exc:
            return _rate_limited_response(exc)
        except ValidationError:
            dummy_otp_work()
        return Response({'message': _FORGOT_MESSAGE})


def _resolve_or_create_django_user(account, new_password):
    """Return the Django user for account, creating + linking one for
    legacy accounts that predate JWT auth (previously reset wrote only
    password_hash, which login never checks, so legacy users reset
    into a void). Caller holds a transaction."""
    profile = (GoalignProfile.objects.select_related('user')
               .filter(account=account).first())
    if profile:
        return profile.user
    user = (User.objects.filter(email__iexact=account.email).first()
            or User.objects.filter(
                username__iexact=username_for_email(account.email)).first())
    if user is None:
        user = User.objects.create_user(
            username=username_for_email(account.email),
            email=account.email.lower(),
            password=new_password,
        )
    GoalignProfile.objects.update_or_create(
        user=user, defaults={'account': account})
    return user


class ResetPasswordView(APIView):
    """POST /api/auth/password/reset {email, code, new_password,
    totp_code?}.

    Generic error for unknown email / wrong / expired / locked-out
    code. If 2FA is enabled, a valid TOTP code is also required
    (revealed only after the reset code itself checks out). On
    success: password validators enforced, code consumed atomically,
    all refresh tokens revoked, user notified by email, legacy
    accounts get a linked Django user so they can actually sign in.
    """

    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetThrottle]

    def post(self, request):
        email = str(request.data.get('email') or '').strip().lower()
        code = str(request.data.get('code') or '').strip()
        new_password = request.data.get('new_password')
        generic = Response({'error': _RESET_GENERIC_ERROR},
                           status=status.HTTP_400_BAD_REQUEST)
        if not isinstance(new_password, str) or not new_password:
            return Response({'error': 'New password is required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        account = None
        if email and '@' in email:
            account = GoalignAccount.objects.filter(
                email__iexact=email).first()
        if account is None:
            dummy_otp_work()
            # Validate against a throwaway user so weak-password
            # responses do not distinguish known/unknown emails.
            try:
                validate_password(
                    new_password,
                    user=User(username=username_for_email(email or 'x'),
                              email=email))
            except ValidationError as exc:
                return Response({'error': ' '.join(exc.messages)},
                                status=status.HTTP_400_BAD_REQUEST)
            return generic
        candidate = User(username=username_for_email(account.email),
                         email=account.email)
        try:
            validate_password(new_password, user=candidate)
        except ValidationError as exc:
            return Response({'error': ' '.join(exc.messages)},
                            status=status.HTTP_400_BAD_REQUEST)

        get_or_create_security(account)
        try:
            with transaction.atomic():
                sec = (AccountSecurity.objects.select_for_update()
                       .get(account=account))
                ok, fields = check_otp_locked(
                    sec, account.id, PURPOSE_PASSWORD_RESET, code)
                if not ok:
                    if fields:
                        sec.save(update_fields=fields + ['updated_at'])
                    return generic
                if sec.totp_enabled:
                    totp_code = (request.data.get('totp_code')
                                 or request.data.get('totpCode'))
                    if not check_totp(sec, totp_code):
                        # Reset code is NOT consumed: the legitimate
                        # user can retry with their authenticator.
                        # Wrong TOTP guesses are failure-counted and
                        # lock TOTP checks after 5.
                        return Response(
                            {'error': 'Enter the 6-digit code from '
                                      'your authenticator app to '
                                      'finish resetting your password.',
                             'code': 'totp_required',
                             'totp_required': True},
                            status=status.HTTP_400_BAD_REQUEST)
                # Consume the code in the same transaction as the
                # password change: single-use even concurrently.
                # A successful reset proves control of the inbox.
                sec.email_verified = True
                sec.email_verified_at = sec.email_verified_at or timezone.now()
                sec.save(update_fields=fields + [
                    'email_verified', 'email_verified_at', 'updated_at'])
                user = _resolve_or_create_django_user(account, new_password)
                user.set_password(new_password)
                user.save(update_fields=['password'])
                account.password_hash = make_password(new_password)
                account.save(update_fields=['password_hash', 'updated_at'])
                revoke_all_refresh_tokens(user)
                transaction.on_commit(
                    lambda: notify_password_changed(account))
        except IntegrityError:
            logger.exception('Password reset integrity error for %s', email)
            return generic
        return Response(
            {'message': 'Password reset successfully. You can now sign in.'})



class SafePasswordView(APIView):
    """POST /api/auth/safe-password {current_password, safe_password,
    totp_code?}. Sets/changes the separate safe (fund) password used
    to authorize VIP purchases. Requires the login password, plus a
    TOTP code when 2FA is enabled, like password change."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [TwoFactorThrottle]

    def post(self, request):
        from .member import ensure_member_profile

        account, error = require_own_account(request)
        if error:
            return error
        if not _password_ok(request, request.data.get('current_password')):
            return Response(
                {'error': 'Current password is incorrect.'},
                status=status.HTTP_403_FORBIDDEN)
        safe_password = request.data.get('safe_password')
        if not isinstance(safe_password, str) or not safe_password:
            return Response(
                {'error': 'Safe password is required.'},
                status=status.HTTP_400_BAD_REQUEST)
        # New safe passwords meet the same strength bar as login
        # passwords (min 8, not common, not all-numeric, not too
        # similar to the account email). Existing shorter safe
        # passwords are not invalidated; they keep working until
        # the user sets a new one.
        candidate = User(
            username=username_for_email(account.email),
            email=account.email)
        try:
            validate_password(safe_password, user=candidate)
        except ValidationError as exc:
            return Response(
                {'error': 'Safe password is too weak: '
                          + ' '.join(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST)
        if _password_ok(request, safe_password):
            return Response(
                {'error': 'Safe password must be different from your '
                          'login password.'},
                status=status.HTTP_400_BAD_REQUEST)
        sec = get_or_create_security(account)
        if sec.totp_enabled:
            with transaction.atomic():
                locked = (AccountSecurity.objects.select_for_update()
                          .get(account=account))
                ok = check_totp(
                    locked,
                    request.data.get('totp_code')
                    or request.data.get('code'))
            if not ok:
                return Response(
                    {'error': 'Enter a valid authenticator code to set '
                              'your safe password.',
                     'code': 'totp_required'},
                    status=status.HTTP_403_FORBIDDEN)
        profile = ensure_member_profile(account)
        profile.safe_password_hash = make_password(safe_password)
        profile.safe_failed_attempts = 0
        profile.safe_locked_until = None
        profile.save(update_fields=[
            'safe_password_hash', 'safe_failed_attempts',
            'safe_locked_until', 'updated_at'])
        return Response({
            'message': 'Safe password saved.',
            'has_safe_password': True,
        })


class StaffPasswordResetView(PasswordResetView):
    """Superadmin reset-by-email, destination rate limited.

    Shares the admin@goaling.us mailbox limit with every other OTP
    dispatch to that address (3 per rolling hour): reset-link spam
    cannot bypass the destination boundary, and a legitimate reset
    under the limit works as before. Reservation happens before the
    form sends anything, whether or not a staff account matches, so
    the 429 behaviour does not enumerate staff emails.
    """

    form_class = StaffPasswordResetForm

    def form_valid(self, form):
        try:
            reservation = reserve_otp_dispatch(
                CHANNEL_EMAIL, form.cleaned_data['email'],
                'staff_password_reset', ip=_client_ip(self.request))
        except OtpRateLimited as exc:
            response = JsonResponse(
                {**exc.as_dict(), 'error': exc.message}, status=429)
            response['Retry-After'] = str(exc.retry_after)
            return response
        try:
            return super().form_valid(form)
        except Exception:
            reservation.release()
            raise
