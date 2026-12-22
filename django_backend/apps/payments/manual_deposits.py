"""Manual deposit submission and admin validation service.

Security model (audit v2 H4/H5/M4): there is NO on-chain verification
integration. The controls are:

1. Asset/network must be an allowlisted pair with an active deposit
   channel; the channel address is snapshotted onto the record.
2. `tx_reference` must be a well-formed hash for the network and is
   unique in normalized form across all accounts, so one transfer
   cannot be claimed twice (by the same or different users, at any
   amount).
3. Approval credits only the admin-entered `verified_amount` (what
   the admin confirmed on an explorer, capped at the claimed amount),
   never the user-claimed amount as-is. The admin who submitted a
   deposit cannot approve it themselves.
4. Per-account pending cap + hourly submission cap bound flooding.

Admins must check the explorer link, destination address and amount
before approving; the audit log records claimed vs verified amounts.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.services import record_admin_action
from apps.authentication.models import GoalignAccount
from apps.ledger.services import post_ledger_transaction

from .models import DepositAddressConfig, ManualDeposit
from .validation import (
    ASSET_NETWORKS,
    SUPPORTED_ASSETS,
    SUPPORTED_NETWORKS,
    explorer_url,
    normalize_tx_reference,
    pair_supported,
    parse_amount,
    validate_txid,
)

__all__ = [
    'ASSET_NETWORKS', 'SUPPORTED_ASSETS', 'SUPPORTED_NETWORKS',
    'ASSET_OPTIONS', 'MANUAL_DEPOSIT_CHANNELS',
    'get_deposit_channels', 'get_all_deposit_channels',
    'serialize_manual_deposit', 'create_manual_deposit',
    'approve_manual_deposit', 'reject_manual_deposit',
]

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

MAX_PENDING_PER_ACCOUNT = 5
MAX_SUBMISSIONS_PER_HOUR = 10
MAX_PROOF_NOTE_LENGTH = 1000
MAX_ADMIN_NOTE_LENGTH = 1000


def _serialize_channel(row):
    return {
        'id': row.id,
        'asset': row.asset,
        'network': row.network,
        'label': row.label or f'{row.asset} ({row.network})',
        'address': row.address,
        'note': row.note,
        'is_active': row.is_active,
    }


def get_deposit_channels():
    """Active channels shown to users."""
    rows = DepositAddressConfig.objects.filter(is_active=True).order_by('asset', 'network')
    return [_serialize_channel(r) for r in rows]


def get_all_deposit_channels():
    """All channels including deactivated ones (admin view)."""
    rows = DepositAddressConfig.objects.all().order_by('asset', 'network')
    return [_serialize_channel(r) for r in rows]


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
        'verified_amount': (
            str(dep.verified_amount) if dep.verified_amount is not None else None),
        'tx_reference': dep.tx_reference,
        'destination_address': dep.destination_address,
        'explorer_url': explorer_url(dep.network, dep.tx_reference),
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
    if not pair_supported(asset, network):
        return None, f'{asset} deposits are not supported on {network}.', 400
    channel = DepositAddressConfig.objects.filter(
        asset=asset, network=network, is_active=True).first()
    if channel is None:
        return None, (
            f'{asset} ({network}) deposits are not available yet.'), 400
    if not tx_reference:
        return None, 'Transaction hash or payment reference is required.', 400
    if len(tx_reference) > 255:
        return None, 'Transaction reference is too long.', 400
    txid_error = validate_txid(network, tx_reference)
    if txid_error:
        return None, txid_error, 400
    if len(proof_note) > MAX_PROOF_NOTE_LENGTH:
        return None, (
            f'Proof note must be at most {MAX_PROOF_NOTE_LENGTH} characters.'), 400
    try:
        amount = parse_amount(data.get('amount'), asset)
    except ValueError as exc:
        return None, str(exc), 400

    pending = ManualDeposit.objects.filter(
        account=account, status='pending').count()
    if pending >= MAX_PENDING_PER_ACCOUNT:
        return None, (
            'You already have the maximum number of pending deposits. '
            'Wait for review before submitting another.'), 429
    recent = ManualDeposit.objects.filter(
        account=account,
        created_at__gte=timezone.now() - timedelta(hours=1)).count()
    if recent >= MAX_SUBMISSIONS_PER_HOUR:
        return None, 'Too many deposit submissions. Try again later.', 429

    normalized = normalize_tx_reference(tx_reference)
    if ManualDeposit.objects.filter(
            tx_reference_normalized=normalized).exists():
        return None, (
            'This transaction reference has already been submitted.'), 409
    try:
        with transaction.atomic():
            dep = ManualDeposit.objects.create(
                account=account,
                asset=asset,
                network=network,
                amount=amount,
                tx_reference=tx_reference,
                tx_reference_normalized=normalized,
                destination_address=channel.address,
                proof_note=proof_note,
                status='pending',
            )
    except IntegrityError:
        # Lost a race against the unique normalized reference.
        return None, (
            'This transaction reference has already been submitted.'), 409
    return dep, None, 201


def approve_manual_deposit(deposit_id, admin_account, note='',
                           request=None, verified_amount=None):
    """Credit the admin-verified amount (never the claimed amount).

    ``verified_amount`` is required and must be <= the claimed amount:
    it is what the admin confirmed arrived at the snapshotted
    destination address on an explorer.
    """
    note = str(note or '').strip()[:MAX_ADMIN_NOTE_LENGTH]
    if verified_amount is None or str(verified_amount).strip() == '':
        return None, (
            'Enter the verified amount confirmed on-chain before '
            'approving.'), 400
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
        if admin_account is not None and dep.account_id == admin_account.id:
            return None, (
                'You cannot approve your own deposit. Another admin '
                'must review it.'), 403
        try:
            verified = parse_amount(
                verified_amount, dep.asset, field='verified amount')
        except ValueError as exc:
            return None, str(exc), 400
        if verified > dep.amount:
            return None, (
                'Verified amount cannot exceed the claimed amount. '
                'Reject and ask the user to resubmit if more arrived.'), 400

        account = GoalignAccount.objects.get(id=dep.account_id)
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
                    'amount': verified,
                },
                {
                    'user': None,
                    'account_type': 'system_manual_deposits',
                    'asset': dep.asset,
                    'direction': 'debit',
                    'amount': verified,
                },
            ],
        )

        dep.status = 'approved'
        dep.credited = True
        dep.verified_amount = verified
        dep.admin_note = note
        dep.reviewed_by = getattr(admin_account, 'email', '') or str(
            getattr(admin_account, 'id', 'admin'))
        dep.reviewed_at = timezone.now()
        dep.save(update_fields=[
            'status', 'credited', 'verified_amount', 'admin_note',
            'reviewed_by', 'reviewed_at', 'updated_at',
        ])
        if request is not None:
            record_admin_action(
                request=request,
                action='MANUAL_DEPOSIT_APPROVED',
                target_type='manual_deposit',
                target_identifier=str(dep.id),
                target_account=account,
                metadata={
                    'asset': dep.asset,
                    'network': dep.network,
                    'claimed_amount': str(dep.amount),
                    'verified_amount': str(verified),
                    'tx_reference': dep.tx_reference,
                    'destination_address': dep.destination_address,
                    'admin_note': dep.admin_note,
                },
            )
    return dep, None, 200


def reject_manual_deposit(deposit_id, admin_account, note='', request=None):
    note = str(note or '').strip()[:MAX_ADMIN_NOTE_LENGTH]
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
        dep.admin_note = note
        dep.reviewed_by = getattr(admin_account, 'email', '') or str(
            getattr(admin_account, 'id', 'admin'))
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
                target_account=account,
                metadata={
                    'asset': dep.asset,
                    'network': dep.network,
                    'claimed_amount': str(dep.amount),
                    'tx_reference': dep.tx_reference,
                    'destination_address': dep.destination_address,
                    'admin_note': dep.admin_note,
                },
            )
    return dep, None, 200
