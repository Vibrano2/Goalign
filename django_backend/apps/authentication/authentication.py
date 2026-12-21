import hashlib
import json
import logging
import os
import threading

from django.contrib.auth.models import User
from django.db import IntegrityError
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from apps.authentication.models import GoalignAccount, GoalignProfile
from apps.authentication.services import ensure_starter_balances

logger = logging.getLogger(__name__)

try:
    import firebase_admin
    from firebase_admin import auth as firebase_auth
    from firebase_admin import credentials as firebase_credentials

    FIREBASE_AVAILABLE = True
except ImportError:  # pragma: no cover - dependency is pinned in requirements
    firebase_admin = None
    firebase_auth = None
    firebase_credentials = None
    FIREBASE_AVAILABLE = False

_firebase_init_lock = threading.Lock()
_firebase_init_attempted = False


def _ensure_firebase_app():
    """Initialize Firebase Admin once, from server-side configuration only.

    Supported configuration (first match wins):
    - FIREBASE_SERVICE_ACCOUNT_JSON: the service-account JSON document
    - FIREBASE_CREDENTIALS_PATH / GOOGLE_APPLICATION_CREDENTIALS: key file path
    - FIREBASE_PROJECT_ID: project ID (enough to verify ID-token audience
      against Google's public certificates)

    Initialization failure is not fatal here: verify_id_token() will then
    fail, and authentication fails closed. There is deliberately no
    unverified-token fallback anywhere in this module.
    """
    global _firebase_init_attempted
    if not FIREBASE_AVAILABLE or _firebase_init_attempted:
        return
    with _firebase_init_lock:
        if _firebase_init_attempted:
            return
        _firebase_init_attempted = True
        try:
            if firebase_admin._apps:
                return
            service_account_json = os.getenv('FIREBASE_SERVICE_ACCOUNT_JSON')
            credentials_path = (
                os.getenv('FIREBASE_CREDENTIALS_PATH')
                or os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
            )
            project_id = os.getenv('FIREBASE_PROJECT_ID')
            if service_account_json:
                cred = firebase_credentials.Certificate(json.loads(service_account_json))
                firebase_admin.initialize_app(cred)
            elif credentials_path:
                cred = firebase_credentials.Certificate(credentials_path)
                firebase_admin.initialize_app(cred)
            elif project_id:
                firebase_admin.initialize_app(options={'projectId': project_id})
            else:
                # Application Default Credentials (e.g. GCP runtime).
                firebase_admin.initialize_app()
        except Exception as exc:
            logger.error('Firebase Admin initialization failed: %s', exc)


def verify_firebase_id_token(id_token):
    """Verify a Firebase ID token. Raises on any failure; never decodes
    an unverified payload."""
    if not FIREBASE_AVAILABLE:
        raise AuthenticationFailed('Authentication provider is unavailable.')
    _ensure_firebase_app()
    try:
        return firebase_auth.verify_id_token(id_token)
    except Exception:
        raise AuthenticationFailed('Invalid or expired authentication token.')


class FirebaseTokenAuthentication(BaseAuthentication):
    """Authenticate solely from a cryptographically verified Firebase
    ID token. The verified UID is the only trusted identity; request
    bodies, query parameters, and headers never supply identity."""

    def authenticate(self, request):
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        if not auth_header.startswith('Bearer '):
            return None

        id_token = auth_header[len('Bearer '):].strip()
        if not id_token:
            return None

        decoded_token = verify_firebase_id_token(id_token)

        uid = decoded_token.get('uid') or decoded_token.get('user_id') or decoded_token.get('sub')
        if not uid:
            raise AuthenticationFailed('Invalid token payload: missing user identifier.')
        uid = str(uid)

        email = decoded_token.get('email') or f'{uid[:10]}@goalign.invalid'
        display_name = (
            decoded_token.get('name')
            or decoded_token.get('display_name')
            or email.split('@')[0]
        )

        # Provision the Goalign account keyed by the verified UID. If the
        # email already belongs to a different UID, fail instead of
        # rebinding that account to this token.
        try:
            account, created = GoalignAccount.objects.get_or_create(
                firebase_uid=uid,
                defaults={
                    'email': email,
                    'display_name': display_name,
                    'vip_level': 0,
                    'kyc_status': 'unverified',
                },
            )
        except IntegrityError:
            raise AuthenticationFailed(
                'An account with this email already exists under a different identity.'
            )
        if created:
            ensure_starter_balances(account.id)

        # Map to a Django user via the profile. The username is derived
        # from a hash of the full UID so distinct UIDs cannot collide
        # into (and take over) another user's Django account.
        try:
            profile = GoalignProfile.objects.select_related('user').get(firebase_uid=uid)
            user = profile.user
        except GoalignProfile.DoesNotExist:
            username = 'fb_' + hashlib.sha256(uid.encode('utf-8')).hexdigest()[:24]
            user, _ = User.objects.get_or_create(
                username=username, defaults={'email': email}
            )
            try:
                profile = GoalignProfile.objects.create(firebase_uid=uid, user=user)
            except IntegrityError:
                profile = GoalignProfile.objects.select_related('user').get(firebase_uid=uid)
                user = profile.user

        if not user.is_active:
            raise AuthenticationFailed('User account is disabled.')

        # Expose the resolved account to views via request.auth without
        # trusting anything the client sent.
        auth_info = dict(decoded_token)
        auth_info['goalign_account_id'] = account.id
        return (user, auth_info)

    def authenticate_header(self, request):
        return 'Bearer'
