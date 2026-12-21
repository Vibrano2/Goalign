"""Manual deposit submission and admin validation service."""
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.services import record_admin_action
from apps.authentication.models import GoalignAccount
from apps.ledger.services import post_ledger_transaction

from .models import DepositAddressConfig, ManualDeposit

SUPPORTED_ASSETS = {
    'BTC', 'ETH', 'SOL', 'XRP', 'USDC', 'USDT',
    'PYUSD', 'DOGE', 'LINK', 'ADA', 'LTC', 'SHIB',
    'TRX', 'BNB',
}
SUPPORTED_NETWORKS = {
    'BTC', 'ERC20', 'SOL', 'XRP', 'TRC20', 'BEP20',
    'DOGE', 'ADA', 'LTC',
}

ASSET_OPTIONS = [
    ('BTC', 'Bitcoin (BTC)'),
    ('ETH', 'Ethereum (ETH)'),
    ('SOL', 'Solana (SOL)'),
    ('XRP', 'XRP (XRP)'),
    ('USDC', 'USD Coin (USDC)'),
    ('USDT', 'Tether (USDT)'),
    ('PYUSD', 'PayPal USD (PYUSD)'),
    ('DOGE', 'Dogecoin (DOGE)'),
    ('LINK', 'Chainlink (LINK)'),
    ('ADA', 'Cardano (ADA)'),
    ('LTC', 'Litecoin (LTC)'),
    ('SHIB', 'Shiba Inu (SHIB)'),
]


def get_deposit_channels():
    rows = DepositAddressConfig.objects.filter(is_active=True).order_by('asset', 'network')
    return [
        {
            'id': r.id,
            'asset': r.asset,
            'network': r.network,
            'label': r.label or f'{r.asset} ({r.network})',
            'address': r.address,
            'note': r.note,
            'is_active': r.is_active,
        }
        for r in rows
    ]


# Backwards-compatible empty fallback if imported directly
MANUAL_DEPOSIT_CHANNELS = []


def serialize_manual_deposit(dep):
    return {
        'id': str(dep.id),
        'account_id': dep.account_id,
        'user_email': getattr(dep.account, 'email', '') if dep.account_id else '',
        'user_name': getattr(dep.account, 'display_name', '') if dep.account_id else '',
        'asset': dep.asset,
        'network': dep.network,
        'amount': str(dep.amount),
        'tx_reference': dep.tx_reference,
        'proof_note': dep.proof_note,
        'status': dep.status,
        'admin_note': dep.admin_note,
        'reviewed_by': dep.reviewed_by,
        'reviewed_at': dep.reviewed_at.isoformat() if dep.reviewed_at else None,
        'credited': dep.credited,
        'created_at': dep.created_at.isoformat() if dep.created_at else None,
    }


def create_manual_deposit(account, data):
    asset = str(data.get('asset') or 'USDT').strip().upper()
    network = str(data.get('network') or 'TRC20').strip().upper()
    tx_reference = str(data.get('tx_reference') or '').strip()
    proof_note = str(data.get('proof_note') or '').strip()

    if asset not in SUPPORTED_ASSETS:
        return None, f'Unsupported asset: {asset}', 400
    if network not in SUPPORTED_NETWORKS:
        return None, f'Unsupported network: {network}', 400
    if not tx_reference:
        return None, 'Transaction hash or payment reference is required.', 400
    if len(tx_reference) > 255:
        return None, 'Transaction reference is too long.', 400

    try:
        amount = Decimal(str(data.get('amount') or '0'))
    except (InvalidOperation, ValueError):
        return None, 'Amount must be a valid number.', 400
    if amount <= 0:
        return None, 'Amount must be greater than zero.', 400

    dep = ManualDeposit.objects.create(
        account=account,
        asset=asset,
        network=network,
        amount=amount,
        tx_reference=tx_reference,
        proof_note=proof_note,
        status='pending',
    )
    return dep, None, 201


def approve_manual_deposit(deposit_id, admin_account, note='', request=None):
    with transaction.atomic():
        dep = (
            ManualDeposit.objects.select_for_update()
            .filter(id=deposit_id)
            .first()
        )
        if not dep:
            return None, 'Deposit not found.', 404
        if dep.status != 'pending' or dep.credited:
            return None, f'Deposit is already {dep.status}.', 409

        account = GoalignAccount.objects.get(id=dep.account_id)
        try:
            post_ledger_transaction(
                reference_id=f'MANUAL_DEP_{dep.id}',
                transaction_type='MANUAL_DEPOSIT',
                description=(
                    f'Manual {dep.asset} ({dep.network}) deposit '
                    f'ref={dep.tx_reference}'
                ),
                entries=[
                    {
                        'user': account,
                        'account_type': 'spot',
                        'asset': dep.asset,
                        'direction': 'credit',
                        'amount': dep.amount,
                    },
                    {
                        'user': None,
                        'account_type': 'system_manual_deposits',
                        'asset': dep.asset,
                        'direction': 'debit',
                        'amount': dep.amount,
                    },
                ],
            )
        except IntegrityError:
            pass

        dep.status = 'approved'
        dep.credited = True
        dep.admin_note = str(note or '').strip()
        dep.reviewed_by = getattr(admin_account, 'email', '') or str(
            getattr(admin_account, 'id', 'admin')
        )
        dep.reviewed_at = timezone.now()
        dep.save(update_fields=[
            'status', 'credited', 'admin_note',
            'reviewed_by', 'reviewed_at', 'updated_at',
        ])

    if request is not None:
        record_admin_action(
            request=request,
            action='MANUAL_DEPOSIT_APPROVED',
            target_type='manual_deposit',
            target_identifier=str(dep.id),
            metadata={
                'asset': dep.asset,
                'network': dep.network,
                'amount': str(dep.amount),
                'tx_reference': dep.tx_reference,
                'admin_note': dep.admin_note,
                'target_email': getattr(account, 'email', ''),
            },
        )
    return dep, None, 200


def reject_manual_deposit(deposit_id, admin_account, note='', request=None):
    with transaction.atomic():
        dep = (
            ManualDeposit.objects.select_for_update()
            .filter(id=deposit_id)
            .first()
        )
        if not dep:
            return None, 'Deposit not found.', 404
        if dep.status != 'pending':
            return None, f'Deposit is already {dep.status}.', 409

        account = GoalignAccount.objects.filter(id=dep.account_id).first()
        dep.status = 'rejected'
        dep.admin_note = str(note or '').strip()
        dep.reviewed_by = getattr(admin_account, 'email', '') or str(
            getattr(admin_account, 'id', 'admin')
        )
        dep.reviewed_at = timezone.now()
        dep.save(update_fields=[
            'status', 'admin_note', 'reviewed_by', 'reviewed_at', 'updated_at',
        ])

    if request is not None:
        record_admin_action(
            request=request,
            action='MANUAL_DEPOSIT_REJECTED',
            target_type='manual_deposit',
            target_identifier=str(dep.id),
            metadata={
                'asset': dep.asset,
                'network': dep.network,
                'amount': str(dep.amount),
                'tx_reference': dep.tx_reference,
                'admin_note': dep.admin_note,
                'target_email': getattr(account, 'email', '') if account else '',
            },
        )
    return dep, None, 200
