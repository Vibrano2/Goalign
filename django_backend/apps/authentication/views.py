import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.identity import get_request_account

logger = logging.getLogger(__name__)


def _account_payload(account):
    return {
        'id': account.id,
        'firebase_uid': account.firebase_uid,
        'email': account.email,
        'display_name': account.display_name,
        'vip_level': account.vip_level,
        'is_admin': account.is_admin,
        'kyc_status': account.kyc_status,
        'web3_eth_address': account.web3_eth_address,
        'web3_sol_address': account.web3_sol_address,
    }


class SyncUserView(APIView):
    """
    POST /api/auth/sync

    Returns the account for the verified Firebase token. Authentication
    (FirebaseTokenAuthentication) provisions the account keyed by the
    token's UID; identity fields in the request body are ignored, so a
    caller can never sync, rebind, or take over another account.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        account = get_request_account(request)
        if account is None:
            return Response(
                {'error': 'Authentication required.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # The only client-supplied field we accept is a display name for
        # the caller's own account, and only to fill it in when empty.
        display_name = request.data.get('displayName') or request.data.get('display_name')
        if display_name and not account.display_name:
            account.display_name = str(display_name)[:255]
            account.save(update_fields=['display_name', 'updated_at'])

        return Response(
            {'success': True, 'user': _account_payload(account)},
            status=status.HTTP_200_OK,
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
        return Response(_account_payload(account), status=status.HTTP_200_OK)
