"""Manual deposit submission and admin validation API views."""
from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record_admin_action
from apps.authentication.identity import require_own_account
from apps.authentication.permissions import (
    IsEmailVerified, IsEmailVerifiedForWrite, IsGoalignAdmin,
)
from apps.authentication.verification import step_up_error

from .manual_deposits import (
    approve_manual_deposit,
    create_manual_deposit,
    get_all_deposit_channels,
    get_deposit_channels,
    reject_manual_deposit,
    serialize_manual_deposit,
)
from .models import DepositAddressConfig, ManualDeposit
from .validation import (
    SUPPORTED_ASSETS,
    SUPPORTED_NETWORKS,
    pair_supported,
    validate_address,
)


class ManualDepositListCreateView(APIView):
    """GET/POST /api/wallet/deposit/manual."""

    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def get(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        deps = ManualDeposit.objects.filter(account=account).order_by('-created_at')[:50]
        return Response({
            'channels': get_deposit_channels(account),
            'deposits': [serialize_manual_deposit(d) for d in deps],
        })

    def post(self, request):
        account, error = require_own_account(
            request, request.data.get('user_id') or request.data.get('userId'))
        if error:
            return error
        dep, err, http_status = create_manual_deposit(account, request.data)
        if err:
            return Response({'error': err}, status=http_status)
        return Response({
            'message': (
                'Deposit submitted for admin validation. It will '
                'appear in your balance after admin validates it.'
                if dep.verification_status == 'admin_review' else
                'Deposit submitted. It credits automatically '
                'once on-chain verification confirms '
                '3 confirmations to your address.'),
            'deposit': serialize_manual_deposit(dep),
        }, status=http_status)


class AdminManualDepositListView(APIView):
    """GET /api/admin/deposits/manual?status=&search=&page=&page_size=
    (admin only)."""

    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def get(self, request):
        qs = ManualDeposit.objects.select_related('account').order_by(
            '-created_at', '-id')
        status_filter = request.query_params.get('status')
        if status_filter in ('pending', 'approved', 'rejected'):
            qs = qs.filter(status=status_filter)
        search = (request.query_params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(tx_reference__icontains=search)
                | Q(destination_address__icontains=search)
                | Q(account__email__icontains=search))
        try:
            page = max(1, int(request.query_params.get('page', 1)))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = int(request.query_params.get('page_size', 50))
        except (TypeError, ValueError):
            page_size = 50
        page_size = min(max(1, page_size), 100)
        total = qs.count()
        offset = (page - 1) * page_size
        return Response({
            'deposits': [
                serialize_manual_deposit(d)
                for d in qs[offset:offset + page_size]],
            'count': total,
            'page': page,
            'page_size': page_size,
            'pages': max(1, -(-total // page_size)),
        })


class AdminApproveManualDepositView(APIView):
    """POST /api/admin/deposits/manual/<uuid>/approve (admin only).

    Admin validation: admin enters the actual received amount.
    With a txid, crediting requires on-chain verification
    (>= 3 confirmations, on-chain amount). Without one,
    maker-checker applies: first admin records amount + reason,
    a second distinct admin approving the same amount credits.
    """

    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def post(self, request, deposit_id):
        # Step-up: approving credits real balance; require TOTP when
        # the admin has 2FA enabled (audit H1), fail closed when the
        # admin identity is unresolved.
        admin_account, gate_error = _admin_step_up(request)
        if gate_error:
            return gate_error
        note = request.data.get('admin_note') or request.data.get('note') or ''
        verified_amount = (
            request.data.get('verified_amount')
            if request.data.get('verified_amount') is not None
            else request.data.get('verifiedAmount'))
        tx_reference = (
            request.data.get('tx_reference')
            or request.data.get('txid')
            or request.data.get('txReference'))
        dep, err, http_status = approve_manual_deposit(
            deposit_id, admin_account, note=note, request=request,
            verified_amount=verified_amount,
            tx_reference=tx_reference)
        if err:
            return Response({'error': err}, status=http_status)
        if dep.verification_status == 'awaiting_second_approval':
            message = (
                'First approval recorded. Nothing has credited: '
                'a second, different admin must approve the same '
                'amount to credit this deposit.')
        elif dep.credited:
            message = (
                'Deposit approved and credited.'
                if dep.verification_status == 'admin_approved' else
                'Deposit verified on-chain and credited.')
        else:
            message = (
                'Transaction verified; it will credit '
                'automatically at 3 confirmations.')
        return Response({
            'message': message,
            'deposit': serialize_manual_deposit(dep),
        }, status=http_status)


class AdminRejectManualDepositView(APIView):
    """POST /api/admin/deposits/manual/<uuid>/reject (admin only)."""

    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def post(self, request, deposit_id):
        # Rejecting burns the deposit claim, so it takes the same
        # TOTP step-up as approving.
        admin_account, gate_error = _admin_step_up(request)
        if gate_error:
            return gate_error
        note = request.data.get('admin_note') or request.data.get('note') or ''
        dep, err, http_status = reject_manual_deposit(
            deposit_id, admin_account, note=note, request=request)
        if err:
            return Response({'error': err}, status=http_status)
        return Response({
            'message': 'Deposit rejected.',
            'deposit': serialize_manual_deposit(dep),
        }, status=http_status)


def _admin_step_up(request):
    """(admin_account, error_response) for sensitive admin actions.

    Fails closed when the admin identity cannot be resolved to a
    Goalign account (no account = no 2FA state to check).
    """
    admin_account, _ = require_own_account(request)
    if admin_account is None:
        return None, Response(
            {'error': 'Your admin account could not be resolved, '
                      'so this action is blocked.',
             'code': 'admin_identity_unresolved'},
            status=status.HTTP_403_FORBIDDEN)
    gate_error = step_up_error(request, admin_account,
                                  require_totp_enrolled=True)
    if gate_error:
        return admin_account, gate_error
    return admin_account, None


class AdminDepositAddressConfigView(APIView):
    """GET/POST /api/admin/deposit-addresses (admin only).

    Replacing the shared deposit address redirects all future
    deposits, so POST requires: TOTP step-up (when 2FA enabled), an
    allowlisted asset/network pair, a well-formed address for the
    network, and ``confirm_address`` re-entered identically. Every
    change is audit-logged with old -> new address (audit H5).
    """

    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def get(self, request):
        return Response({'addresses': get_all_deposit_channels()})

    def post(self, request):
        admin_account, gate_error = _admin_step_up(request)
        if gate_error:
            return gate_error
        asset = str(request.data.get('asset') or '').strip().upper()
        network = str(request.data.get('network') or '').strip().upper()
        address = str(request.data.get('address') or '').strip()
        confirm = str(
            request.data.get('confirm_address')
            or request.data.get('confirmAddress') or '').strip()
        label = str(request.data.get('label') or '').strip()
        note = str(request.data.get('note') or '').strip()

        if asset not in SUPPORTED_ASSETS:
            return Response({'error': f'Unsupported asset: {asset}'}, status=400)
        if network not in SUPPORTED_NETWORKS:
            return Response({'error': f'Unsupported network: {network}'}, status=400)
        if not pair_supported(asset, network):
            return Response(
                {'error': f'{asset} deposits are not supported on {network}.'},
                status=400)
        if not address:
            return Response({'error': 'Address is required.'}, status=400)
        address_error = validate_address(network, address)
        if address_error:
            return Response({'error': address_error}, status=400)
        if confirm != address:
            return Response(
                {'error': 'Re-enter the address in confirm_address to '
                          'confirm this change.'},
                status=400)
        if len(label) > 100 or len(note) > 500:
            return Response(
                {'error': 'Label (max 100) or note (max 500) is too long.'},
                status=400)

        with transaction.atomic():
            existing = (
                DepositAddressConfig.objects.select_for_update()
                .filter(asset=asset, network=network).first())
            old_address = existing.address if existing else None
            was_active = existing.is_active if existing else None
            obj, created = DepositAddressConfig.objects.update_or_create(
                asset=asset,
                network=network,
                defaults={
                    'address': address,
                    'label': label or f'{asset} ({network})',
                    'note': note,
                    'is_active': True,
                },
            )
            record_admin_action(
                request=request,
                action='DEPOSIT_ADDRESS_CHANGED',
                target_type='deposit_address_config',
                target_identifier=f'{asset}/{network}',
                metadata={
                    'asset': asset,
                    'network': network,
                    'created': created,
                    'old_address': old_address,
                    'new_address': address,
                    'was_active': was_active,
                },
            )
        return Response({
            'message': 'Deposit address saved.',
            'address': {
                'id': obj.id,
                'asset': obj.asset,
                'network': obj.network,
                'label': obj.label,
                'address': obj.address,
                'note': obj.note,
                'is_active': obj.is_active,
            },
        }, status=201 if created else 200)


class AdminDepositAddressActiveView(APIView):
    """POST /api/admin/deposit-addresses/<id>/deactivate|reactivate.

    Deactivating stops new manual-deposit submissions for the pair
    (existing pending deposits keep their address snapshot).
    """

    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def post(self, request, config_id, action):
        if action not in ('deactivate', 'reactivate'):
            return Response({'error': 'Invalid action'}, status=400)
        admin_account, gate_error = _admin_step_up(request)
        if gate_error:
            return gate_error
        with transaction.atomic():
            obj = (
                DepositAddressConfig.objects.select_for_update()
                .filter(id=config_id).first())
            if obj is None:
                return Response(
                    {'error': 'Deposit address not found.'}, status=404)
            target_active = action == 'reactivate'
            if obj.is_active != target_active:
                obj.is_active = target_active
                obj.save(update_fields=['is_active', 'updated_at'])
                record_admin_action(
                    request=request,
                    action=(
                        'DEPOSIT_ADDRESS_REACTIVATED' if target_active
                        else 'DEPOSIT_ADDRESS_DEACTIVATED'),
                    target_type='deposit_address_config',
                    target_identifier=f'{obj.asset}/{obj.network}',
                    metadata={
                        'asset': obj.asset,
                        'network': obj.network,
                        'address': obj.address,
                    },
                )
        return Response({
            'message': f'Deposit address {action}d.',
            'address': {
                'id': obj.id,
                'asset': obj.asset,
                'network': obj.network,
                'label': obj.label,
                'address': obj.address,
                'note': obj.note,
                'is_active': obj.is_active,
            },
        })
