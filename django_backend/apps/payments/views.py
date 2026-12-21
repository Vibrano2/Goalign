"""Manual deposit submission and admin validation API views."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.identity import require_own_account
from apps.authentication.permissions import IsGoalignAdmin

from .manual_deposits import (
    SUPPORTED_ASSETS,
    SUPPORTED_NETWORKS,
    approve_manual_deposit,
    create_manual_deposit,
    get_deposit_channels,
    reject_manual_deposit,
    serialize_manual_deposit,
)
from .models import DepositAddressConfig, ManualDeposit


class ManualDepositListCreateView(APIView):
    """GET/POST /api/wallet/deposit/manual."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        deps = ManualDeposit.objects.filter(account=account).order_by('-created_at')[:50]
        return Response({
            'channels': get_deposit_channels(),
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
            'message': 'Deposit submitted and pending admin verification.',
            'deposit': serialize_manual_deposit(dep),
        }, status=http_status)


class AdminManualDepositListView(APIView):
    """GET /api/admin/deposits/manual (admin only)."""

    permission_classes = [IsGoalignAdmin]

    def get(self, request):
        qs = ManualDeposit.objects.select_related('account').order_by('-created_at')
        status_filter = request.query_params.get('status')
        if status_filter in ('pending', 'approved', 'rejected'):
            qs = qs.filter(status=status_filter)
        return Response({
            'deposits': [serialize_manual_deposit(d) for d in qs[:100]],
        })


class AdminApproveManualDepositView(APIView):
    """POST /api/admin/deposits/manual/<uuid>/approve (admin only)."""

    permission_classes = [IsGoalignAdmin]

    def post(self, request, deposit_id):
        admin_account, _ = require_own_account(request)
        note = request.data.get('admin_note') or request.data.get('note') or ''
        dep, err, http_status = approve_manual_deposit(
            deposit_id, admin_account, note=note, request=request)
        if err:
            return Response({'error': err}, status=http_status)
        return Response({
            'message': 'Deposit approved and user balance credited.',
            'deposit': serialize_manual_deposit(dep),
        }, status=http_status)


class AdminRejectManualDepositView(APIView):
    """POST /api/admin/deposits/manual/<uuid>/reject (admin only)."""

    permission_classes = [IsGoalignAdmin]

    def post(self, request, deposit_id):
        admin_account, _ = require_own_account(request)
        note = request.data.get('admin_note') or request.data.get('note') or ''
        dep, err, http_status = reject_manual_deposit(
            deposit_id, admin_account, note=note, request=request)
        if err:
            return Response({'error': err}, status=http_status)
        return Response({
            'message': 'Deposit rejected.',
            'deposit': serialize_manual_deposit(dep),
        }, status=http_status)


class AdminDepositAddressConfigView(APIView):
    """GET/POST /api/admin/deposit-addresses (admin only)."""

    permission_classes = [IsGoalignAdmin]

    def get(self, request):
        return Response({'addresses': get_deposit_channels()})

    def post(self, request):
        asset = str(request.data.get('asset') or '').strip().upper()
        network = str(request.data.get('network') or '').strip().upper()
        address = str(request.data.get('address') or '').strip()
        label = str(request.data.get('label') or '').strip()
        note = str(request.data.get('note') or '').strip()

        if asset not in SUPPORTED_ASSETS:
            return Response({'error': f'Unsupported asset: {asset}'}, status=400)
        if network not in SUPPORTED_NETWORKS:
            return Response({'error': f'Unsupported network: {network}'}, status=400)
        if not address:
            return Response({'error': 'Address is required.'}, status=400)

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
