from rest_framework.exceptions import APIException
from rest_framework.permissions import BasePermission, SAFE_METHODS

from apps.authentication.identity import get_request_account


def _in_group(request, name):
    user = getattr(request, 'user', None)
    return bool(
        user
        and user.is_authenticated
        and user.groups.filter(name=name).exists()
    )


def is_effective_admin(user, account=None):
    """Same grant logic as IsGoalignAdmin, for payloads/guards.

    True for ADMIN/SUPERADMIN group members and accounts flagged
    is_admin. Staff/superuser alone does not count.
    """
    if not user or not user.is_authenticated:
        return False
    if user.groups.filter(name__in=('ADMIN', 'SUPERADMIN')).exists():
        return True
    return bool(account and account.is_admin)


class IsSupport(BasePermission):
    def has_permission(self, request, view):
        return _in_group(request, 'SUPPORT')


class IsKYCReviewer(BasePermission):
    def has_permission(self, request, view):
        return _in_group(request, 'KYC_REVIEWER') or _in_group(request, 'ADMIN') or _in_group(request, 'SUPERADMIN')


class IsFinanceOperator(BasePermission):
    def has_permission(self, request, view):
        return _in_group(request, 'FINANCE_OPERATOR') or _in_group(request, 'ADMIN') or _in_group(request, 'SUPERADMIN')


class IsGoalignAdmin(BasePermission):
    """Goalign back-office admin.

    Granted explicitly, via the ADMIN/SUPERADMIN Django group or the
    account's is_admin flag. Being Django staff/superuser alone does not
    grant financial back-office access.
    """

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return False
        return is_effective_admin(user, get_request_account(request))


class IsSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        # Native Django superusers (is_superuser) do NOT automatically get
        # Goalign financial bypass. Must explicitly belong to SUPERADMIN.
        return _in_group(request, 'SUPERADMIN')


class EmailVerificationRequired(APIException):
    status_code = 403
    default_detail = {
        'error': 'Verify your email address to continue. '
                 'Enter the 6-digit code we sent you.',
        'code': 'email_verification_required',
    }
    default_code = 'email_verification_required'


def _email_verified(request):
    account = get_request_account(request)
    if account is None:
        return False
    from apps.authentication.models import AccountSecurity
    sec = AccountSecurity.objects.filter(account=account).first()
    return bool(sec and sec.email_verified)


class IsEmailVerified(BasePermission):
    """Authenticated + email OTP verified (all methods). Admin too."""

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return False
        if not _email_verified(request):
            raise EmailVerificationRequired()
        return True


class IsEmailVerifiedForWrite(BasePermission):
    """Read-only allowed unverified; writes need email verification."""

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return False
        if not _email_verified(request):
            raise EmailVerificationRequired()
        return True
