from rest_framework.permissions import BasePermission

from apps.authentication.identity import get_request_account


def _in_group(request, name):
    user = getattr(request, 'user', None)
    return bool(
        user
        and user.is_authenticated
        and user.groups.filter(name=name).exists()
    )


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
        if _in_group(request, 'ADMIN') or _in_group(request, 'SUPERADMIN'):
            return True
        account = get_request_account(request)
        return bool(account and account.is_admin)


class IsSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        # Native Django superusers (is_superuser) do NOT automatically get
        # Goalign financial bypass. Must explicitly belong to SUPERADMIN.
        return _in_group(request, 'SUPERADMIN')
