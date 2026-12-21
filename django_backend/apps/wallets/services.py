"""Withdrawal completion/refund: the single row-locked path shared by
the React admin API and the Django-admin queue (audit v2 H7).

Both surfaces call these functions, so a withdrawal can be completed
or refunded exactly once, the refund always uses the same ledger
reference (``WD_REFUND_<uuid>``), and completion always requires a
well-formed, never-before-used provider txid for the network.
"""
from django.db import IntegrityError, transaction

from apps.audit.services import record_admin_action, withdrawal_action_name
from apps.authentication.models import GoalignAccount
from apps.ledger.services import post_ledger_transaction
from apps.payments.validation import normalize_tx_reference, validate_txid

from .models import WithdrawalRequest


def _lock_withdrawal(withdrawal_uuid):
    return (
        WithdrawalRequest.objects.select_for_update()
        .filter(withdrawal_uuid=withdrawal_uuid)
        .first()
    )


def complete_withdrawal(withdrawal_uuid, provider_txid, request,
                        source='react_admin_api'):
    """Mark pending withdrawal completed with a real provider txid.

    Returns (withdrawal, error_message, http_status)."""
    provider_txid = str(provider_txid or '').strip()
    if not provider_txid:
        return None, (
            'Provider transaction ID is required to approve a '
            'withdrawal.'), 400
    try:
        with transaction.atomic():
            wd = _lock_withdrawal(withdrawal_uuid)
            if wd is None:
                return None, 'Withdrawal request not found', 404
            if wd.status != 'pending':
                return None, f'Withdrawal is already {wd.status}.', 409
            txid_error = validate_txid(wd.network, provider_txid)
            if txid_error:
                return None, txid_error, 400
            normalized = normalize_tx_reference(provider_txid)
            reused = (
                WithdrawalRequest.objects
                .exclude(id=wd.id)
                .filter(provider_txid__isnull=False)
                .exclude(provider_txid='')
            )
            # Compare normalized in Python: stored txids predate
            # normalization (case / 0x-prefix variants must collide).
            for other_txid in reused.values_list('provider_txid', flat=True):
                if normalize_tx_reference(other_txid) == normalized:
                    return None, (
                        'This transaction ID has already been used for '
                        'another withdrawal.'), 409
            previous_status = wd.status
            wd.status = 'completed'
            wd.provider_txid = provider_txid
            wd.save(update_fields=['status', 'provider_txid', 'updated_at'])
            owner = GoalignAccount.objects.filter(id=wd.user_id).first()
            record_admin_action(
                request, withdrawal_action_name('completed'),
                'WithdrawalRequest', str(wd.withdrawal_uuid),
                target_account=owner or wd.user_id,
                metadata={
                    'source': source,
                    'before': {'status': previous_status},
                    'after': {'status': 'completed'},
                    'amount': str(wd.amount),
                    'asset': wd.asset,
                    'network': wd.network,
                    'provider_txid': provider_txid,
                },
            )
            return wd, None, 200
    except IntegrityError:
        # Partial unique index on lower(provider_txid) (SQL 08).
        return None, (
            'This transaction ID has already been used for another '
            'withdrawal.'), 409


def reject_withdrawal(withdrawal_uuid, request, source='react_admin_api',
                      reason=''):
    """Reject a pending withdrawal and refund exactly once.

    Returns (withdrawal, error_message, http_status)."""
    with transaction.atomic():
        wd = _lock_withdrawal(withdrawal_uuid)
        if wd is None:
            return None, 'Withdrawal request not found', 404
        if wd.status != 'pending':
            return None, f'Withdrawal is already {wd.status}.', 409
        owner = GoalignAccount.objects.filter(id=wd.user_id).first()
        if owner is None:
            return None, 'Withdrawal owner not found', 404
        previous_status = wd.status
        wd.status = 'rejected'
        wd.save(update_fields=['status', 'updated_at'])
        post_ledger_transaction(
            reference_id=f'WD_REFUND_{wd.withdrawal_uuid}',
            transaction_type='WITHDRAWAL_REJECT_REFUND',
            description=f'Refund for rejected withdrawal {wd.withdrawal_uuid}',
            entries=[
                {'user': owner, 'account_type': 'spot', 'asset': wd.asset,
                 'direction': 'credit', 'amount': wd.amount},
                {'user': None, 'account_type': 'system_withdrawals',
                 'asset': wd.asset, 'direction': 'debit',
                 'amount': wd.amount},
            ],
        )
        record_admin_action(
            request, withdrawal_action_name('rejected'),
            'WithdrawalRequest', str(wd.withdrawal_uuid),
            target_account=owner,
            metadata={
                'source': source,
                'before': {'status': previous_status},
                'after': {'status': 'rejected'},
                'amount': str(wd.amount),
                'asset': wd.asset,
                'network': wd.network,
                'reason': str(reason or '')[:500],
            },
        )
        return wd, None, 200
