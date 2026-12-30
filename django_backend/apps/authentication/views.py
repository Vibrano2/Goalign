"""Django-native JWT auth endpoints.

Register/login issue SimpleJWT access + refresh tokens; the access token
authenticates API requests (JWTAuthentication), refresh tokens rotate on
use and are blacklisted on rotation/logout. Identity for every private
endpoint is derived from the token's Django user via identity.py.
"""
import logging

from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from apps.authentication.identity import get_request_account
from apps.authentication.permissions import is_effective_admin
from apps.authentication.models import (
    AccountSecurity, GoalignAccount, GoalignProfile,
)
from apps.authentication.disposable_email import is_disposable_email
from apps.authentication.member import (
    apply_vip_expiry, ensure_member_profile, find_referrer,
)
from apps.authentication.services import ensure_starter_balances
from apps.authentication.otp_rate_limit import OtpRateLimited
from apps.authentication.verification import (
    PURPOSE_EMAIL_VERIFY, check_totp, get_security,
    issue_and_send_otp, username_for_email as _username_for_email,
)

logger = logging.getLogger(__name__)


class AuthRateThrottle(AnonRateThrottle):
    """Credential endpoints are ours now: throttle per IP (scope 'auth',
    rate configured in REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'])."""

    scope = 'auth'


class RefreshRateThrottle(AnonRateThrottle):
    """Refresh gets its own, higher per-IP budget: session restore
    refreshes on every page load/reload, so sharing the 10/min
    credential budget logged active users out with 429s (page-test
    retest). Refresh tokens are high-entropy and single-use
    (rotation + blacklist), so this stays a bounded abuse limit."""

    scope = 'auth_refresh'


def _account_payload(account, user=None):
    account = apply_vip_expiry(account)
    sec = get_security(account)
    member = ensure_member_profile(account)
    return {
        'referral_code': member.referral_code,
        'vip_expires_at': (member.vip_expires_at.isoformat()
                           if member.vip_expires_at else None),
        'email_verified': bool(sec and sec.email_verified),
        'id': account.id,
        'legacy_uid': account.legacy_uid,
        'email': account.email,
        'display_name': account.display_name,
        'vip_level': account.vip_level,
        'is_admin': is_effective_admin(user, account) if user else account.is_admin,
        'kyc_status': account.kyc_status,
        'web3_eth_address': account.web3_eth_address,
        'web3_sol_address': account.web3_sol_address,
    }


def _token_payload(user, account):
    refresh = RefreshToken.for_user(user)
    return {
        'access': str(refresh.access_token),
        'refresh': str(refresh),
        'user': _account_payload(account, user),
    }


def _normalize_email(value):
    return str(value or '').strip().lower()




def _ensure_account(user):
    """Return the GoalignAccount for a Django user, provisioning the
    account + profile link if missing (e.g. admin-created users)."""
    account = None
    profile = GoalignProfile.objects.select_related('account').filter(user=user).first()
    if profile and profile.account_id:
        account = profile.account
    if account is None and user.email:
        account = GoalignAccount.objects.filter(email=user.email).first()
    if account is None:
        account = GoalignAccount.objects.create(
            email=user.email,
            display_name=user.email.split('@')[0] if user.email else user.username,
            vip_level=0,
            kyc_status='unverified',
        )
        ensure_starter_balances(account.id)
    ensure_member_profile(account)
    if profile is None:
        GoalignProfile.objects.create(user=user, account=account)
    elif not profile.account_id:
        profile.account = account
        profile.save(update_fields=['account'])
    return account


class RegisterView(APIView):
    """POST /api/auth/register {email, password, display_name?}

    Creates the Django user, GoalignAccount, and profile link atomically
    and returns access + refresh tokens with the account payload.
    """

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        email = _normalize_email(request.data.get('email'))
        password = request.data.get('password') or ''
        display_name = (
            request.data.get('display_name') or request.data.get('displayName') or ''
        )
        display_name = str(display_name).strip()[:255] or email.split('@')[0]

        try:
            validate_email(email)
        except ValidationError:
            return Response(
                {'error': 'Enter a valid email address.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if is_disposable_email(email):
            return Response(
                {'error': 'Disposable email addresses are not '
                          'accepted. Please register with a permanent '
                          'email address.',
                 'code': 'DISPOSABLE_EMAIL'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not isinstance(password, str) or not password:
            return Response(
                {'error': 'Password is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        candidate = User(username=_username_for_email(email), email=email)
        try:
            validate_password(password, user=candidate)
        except ValidationError as exc:
            return Response(
                {'error': ' '.join(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        referral_code = str(
            request.data.get('referral_code')
            or request.data.get('referralCode') or '').strip()
        referrer = find_referrer(referral_code) if referral_code else None
        if referral_code and referrer is None:
            return Response(
                {'error': 'That referral code was not found. '
                          'Check it or leave it blank.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (
            User.objects.filter(email__iexact=email).exists()
            or GoalignAccount.objects.filter(email__iexact=email).exists()
        ):
            return Response(
                {'error': 'An account with this email already exists.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    username=_username_for_email(email),
                    email=email,
                    password=password,
                )
                account = GoalignAccount.objects.create(
                    email=email,
                    display_name=display_name,
                    vip_level=0,
                    kyc_status='unverified',
                )
                GoalignProfile.objects.create(user=user, account=account)
                ensure_member_profile(account, referred_by=referrer)
                ensure_starter_balances(account.id)
        except IntegrityError:
            return Response(
                {'error': 'An account with this email already exists.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payload = _token_payload(user, account)
        # Mandatory email OTP: send verification code right away. If
        # delivery fails the account still exists; user can resend
        # from the Verify Email screen.
        try:
            sent = issue_and_send_otp(
                account, PURPOSE_EMAIL_VERIFY,
                ip=request.META.get('REMOTE_ADDR'))
        except OtpRateLimited as exc:
            # Account exists; verification email is destination
            # limited. Honest flag + retry, resend works after window.
            sent = False
            payload['verification_email_error'] = exc.message
            payload['verification_email_code'] = exc.code
            payload['verification_email_retry_after'] = exc.retry_after
        payload['verification_email_sent'] = bool(sent)
        if sent is None:
            payload['verification_email_error'] = (
                'We could not send the verification email. '
                'Use Resend on the next screen to try again.')
        return Response(payload, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    """POST /api/auth/login {email, password, totp_code?}

    Generic error on any failure so the endpoint does not reveal whether
    an email is registered.
    """

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        email = _normalize_email(request.data.get('email'))
        password = request.data.get('password') or ''
        generic = Response(
            {'error': 'Invalid email or password.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )
        if not email or not isinstance(password, str) or not password:
            return generic

        user_record = User.objects.filter(email__iexact=email).first()
        if user_record is None:
            # Run a password hash anyway to keep timing uniform.
            User().set_password(password)
            return generic
        user = authenticate(
            request, username=user_record.username, password=password
        )
        if user is None or not user.is_active:
            return generic

        with transaction.atomic():
            account = _ensure_account(user)

        # 2FA gate (audit H1): a correct password alone never issues
        # tokens for a TOTP-enabled account. The client re-submits
        # email+password+totp_code; no intermediate token is issued,
        # so there is nothing extra to steal or replay. Revealing
        # totp_required here is safe: the password already checked out.
        sec = get_security(account)
        if sec and sec.totp_enabled:
            totp_code = (request.data.get('totp_code')
                         or request.data.get('totpCode'))
            if not totp_code:
                return Response(
                    {'error': 'Enter the 6-digit code from your '
                              'authenticator app.',
                     'code': 'totp_required', 'totp_required': True},
                    status=status.HTTP_401_UNAUTHORIZED)
            with transaction.atomic():
                locked = (AccountSecurity.objects.select_for_update()
                          .get(account=account))
                ok = check_totp(locked, totp_code)
            if not ok:
                return Response(
                    {'error': 'Invalid authenticator code.',
                     'code': 'totp_invalid', 'totp_required': True},
                    status=status.HTTP_401_UNAUTHORIZED)
        return Response(_token_payload(user, account), status=status.HTTP_200_OK)


class RefreshView(TokenRefreshView):
    """POST /api/auth/refresh {refresh} -> {access, refresh}

    Rotation + blacklist-after-rotation are enabled in SIMPLE_JWT
    settings, so each refresh token is single-use.
    """

    throttle_classes = [RefreshRateThrottle]


class LogoutView(APIView):
    """POST /api/auth/logout {refresh} — blacklists the refresh token."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh = request.data.get('refresh')
        if not refresh:
            return Response(
                {'error': 'Refresh token is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            token = RefreshToken(refresh)
        except TokenError:
            return Response(
                {'error': 'Invalid or expired refresh token.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if str(token.get('user_id')) != str(request.user.pk):
            return Response(
                {'error': 'Refresh token does not belong to this user.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        token.blacklist()
        return Response({'success': True}, status=status.HTTP_200_OK)


class SyncUserView(APIView):
    """POST /api/auth/sync — removed with the move to JWT auth.

    Kept as a 410 so stale clients fail loudly instead of silently.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        return Response(
            {'error': 'This endpoint has been removed. Use /api/auth/login or /api/auth/register.'},
            status=status.HTTP_410_GONE,
        )


class CurrentUserView(APIView):
    """
    GET /api/auth/me

    Returns the authenticated caller's own account. Query parameters and
    headers naming another user are ignored.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        account = get_request_account(request)
        if account is None:
            return Response(
                {'error': 'Authentication required.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        return Response(_account_payload(account, request.user), status=status.HTTP_200_OK)
