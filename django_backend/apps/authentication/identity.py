"""Resolve the caller's Goalign account from the authenticated request.

Identity comes only from the verified Firebase token (see
authentication.FirebaseTokenAuthentication). Client-supplied user IDs in
bodies, query strings, URLs, or headers are never trusted; at most they
are checked for consistency with the authenticated account.
"""
from rest_framework import status
from rest_framework.response import Response

from apps.authentication.models import GoalignAccount, GoalignProfile


def get_request_account(request):
    """Return the GoalignAccount for the authenticated caller, or None."""
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return None

    auth_info = getattr(request, 'auth', None)
    if isinstance(auth_info, dict) and auth_info.get('goalign_account_id'):
        account = GoalignAccount.objects.filter(id=auth_info['goalign_account_id']).first()
        if account:
            return account

    profile = (
        GoalignProfile.objects.filter(user=user).only('firebase_uid').first()
    )
    if profile:
        return GoalignAccount.objects.filter(firebase_uid=profile.firebase_uid).first()
    return None


def account_matches_identifier(account, identifier):
    """True if a client-supplied identifier refers to this account."""
    if identifier is None or identifier == '':
        return True
    return str(identifier) in (str(account.id), str(account.firebase_uid))


def require_own_account(request, identifier=None):
    """Return (account, error_response).

    Exactly one of the two is not None. If the client supplied an
    identifier (URL/body/query) that names a different account, the
    request is rejected with 403 instead of acting on that account.
    """
    account = get_request_account(request)
    if account is None:
        return None, Response(
            {'error': 'Authentication required.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )
    if not account_matches_identifier(account, identifier):
        return None, Response(
            {'error': 'You can only access your own account.'},
            status=status.HTTP_403_FORBIDDEN,
        )
    return account, None
