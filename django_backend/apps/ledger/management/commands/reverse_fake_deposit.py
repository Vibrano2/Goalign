"""Reverse one proven fake deposit credit. Dry-run by default.

Prepared for the account 4 / 0.2 BTC fake credit (owner-approved
2026-12-31). The command first proves, read-only, that exactly
one credited deposit and exactly one ledger transaction match
(account, asset, amount), that the spot balance still covers the
reversal without going negative, and reports every withdrawal
and later debit for the asset. Any mismatch stops it.

Execution additionally requires --execute, a --backup-file path
(the ledger/deposit/balance rows are written there first), and
the typed confirmation environment variable:

    CONFIRM_FAKE_DEPOSIT_REVERSAL='REVERSE 0.2 BTC ACCOUNT 4' \\
    python manage.py reverse_fake_deposit --execute \\
        --backup-file ~/backups/fake-deposit-reversal.json

The reversal itself is proper double-entry compensating entries
via apps.ledger.services.reverse_transaction (which also marks
the original reversed and refuses a second reversal), plus an
append-only audit log entry. The deposit row is left untouched:
status stays approved/credited so it can never credit again.
"""
import json
import os
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.audit.models import AuditLog
from apps.ledger.models import LedgerEntry, LedgerTransaction
from apps.ledger.services import reverse_transaction
from apps.payments.models import ManualDeposit
from apps.wallets.models import Balance, WithdrawalRequest


def _row(obj, fields):
    out = {}
    for field in fields:
        value = getattr(obj, field)
        out[field] = str(value) if value is not None else None
    return out


def inspect(account_id, asset, amount):
    """Read-only proof. Returns (report, deposit, ledger_tx)."""
    deposits = list(ManualDeposit.objects.filter(
        account_id=account_id, asset=asset, credited=True,
        verified_amount=amount).order_by('created_at'))
    entries = list(LedgerEntry.objects.filter(
        user_id=account_id, asset=asset, direction='credit',
        amount=amount).select_related('ledger_transaction')
        .order_by('created_at'))
    tx_ids = {e.ledger_transaction_id for e in entries}
    balance = Balance.objects.filter(
        user_id=account_id, asset=asset,
        account_type='spot').first()
    withdrawals = list(WithdrawalRequest.objects.filter(
        user_id=account_id, asset=asset).order_by('created_at'))
    report = {
        'account_id': account_id,
        'asset': asset,
        'amount': str(amount),
        'matching_credited_deposits': [
            _row(d, ['id', 'status', 'verification_status',
                     'verified_amount', 'tx_reference',
                     'destination_address', 'created_at'])
            for d in deposits],
        'matching_credit_entries': [
            {'entry_id': str(e.id),
             'ledger_transaction_id': str(e.ledger_transaction_id),
             'reference_id': e.ledger_transaction.reference_id,
             'transaction_type':
                 e.ledger_transaction.transaction_type,
             'status': e.ledger_transaction.status,
             'account_type': e.account_type,
             'created_at': str(e.created_at)}
            for e in entries],
        'balance_before': (
            _row(balance, ['total', 'available', 'locked'])
            if balance else None),
        'balance_after': (
            {'total': str(balance.total - amount),
             'available': str(balance.available - amount),
             'locked': str(balance.locked)}
            if balance else None),
        'withdrawals': [
            _row(w, ['id', 'withdrawal_uuid', 'amount', 'status',
                     'created_at']) for w in withdrawals],
    }
    problems = []
    if len(deposits) != 1:
        problems.append(
            f'expected exactly 1 matching credited deposit, '
            f'found {len(deposits)}')
    if len(entries) != 1 or len(tx_ids) != 1:
        problems.append(
            f'expected exactly 1 matching credit entry in 1 '
            f'ledger transaction, found {len(entries)} entries '
            f'in {len(tx_ids)} transactions')
    deposit = deposits[0] if len(deposits) == 1 else None
    ledger_tx = None
    if len(tx_ids) == 1:
        ledger_tx = LedgerTransaction.objects.get(
            id=next(iter(tx_ids)))
        report['ledger_transaction'] = _row(
            ledger_tx, ['id', 'reference_id', 'transaction_type',
                        'status', 'description', 'created_at'])
        report['ledger_entries'] = [
            _row(e, ['id', 'user_id', 'account_type', 'asset',
                     'direction', 'amount', 'created_at'])
            for e in ledger_tx.ledgerentry_set.order_by('created_at')]
        if ledger_tx.status == 'reversed':
            problems.append('ledger transaction already reversed')
        if not ledger_tx.reference_id:
            problems.append(
                'ledger transaction has no reference_id; '
                'reverse_transaction cannot target it')
        if deposit is not None and ledger_tx.reference_id != \
                f'MANUAL_DEP_{deposit.id}':
            problems.append(
                'ledger reference does not match the deposit '
                f'(reference={ledger_tx.reference_id}, '
                f'deposit={deposit.id}); refusing to guess')
    if balance is None:
        problems.append('no spot balance row for asset')
    else:
        if balance.available < amount:
            problems.append(
                f'available {balance.available} {asset} does not '
                f'cover reversal of {amount}; balance would go '
                f'negative (funds already spent/withdrawn)')
        if balance.total - amount < balance.locked:
            problems.append(
                'reversal would leave total below locked funds')
    active_withdrawals = [
        w for w in withdrawals
        if w.status in ('pending', 'processing', 'completed')]
    if active_withdrawals:
        report['active_or_completed_withdrawals'] = len(
            active_withdrawals)
    report['problems'] = problems
    report['safe_to_reverse'] = not problems
    return report, deposit, ledger_tx


class Command(BaseCommand):
    help = ('Dry-run (default) or execute reversal of one proven '
            'fake deposit credit.')

    def add_arguments(self, parser):
        parser.add_argument('--account-id', type=int, default=4)
        parser.add_argument('--asset', default='BTC')
        parser.add_argument('--amount', default='0.2')
        parser.add_argument('--execute', action='store_true')
        parser.add_argument('--backup-file', default='')

    def handle(self, *args, **options):
        account_id = options['account_id']
        asset = options['asset'].strip().upper()
        amount = Decimal(options['amount'])
        report, deposit, ledger_tx = inspect(
            account_id, asset, amount)
        self.stdout.write(json.dumps(report, indent=2, default=str))
        if not report['safe_to_reverse']:
            raise CommandError(
                'STOP: proof failed: '
                + '; '.join(report['problems']))
        if not options['execute']:
            self.stdout.write(
                'DRY RUN: proof passed, nothing changed. '
                'Re-run with --execute, --backup-file and the '
                'typed confirmation env to reverse.')
            return
        expected = f'REVERSE {amount.normalize()} {asset} ' \
                   f'ACCOUNT {account_id}'
        if os.environ.get('CONFIRM_FAKE_DEPOSIT_REVERSAL') != expected:
            raise CommandError(
                'STOP: set CONFIRM_FAKE_DEPOSIT_REVERSAL to the '
                f'exact typed confirmation: {expected!r}')
        backup_file = options['backup_file']
        if not backup_file:
            raise CommandError(
                'STOP: --backup-file is required to execute.')
        backup = {
            'report': report,
            'deposit': _row(deposit, [
                'id', 'account_id', 'asset', 'network', 'amount',
                'verified_amount', 'onchain_amount', 'status',
                'verification_status', 'tx_reference',
                'destination_address', 'credited', 'created_at']),
        }
        with open(os.path.expanduser(backup_file), 'w') as fh:
            json.dump(backup, fh, indent=2, default=str)
            fh.flush()
            os.fsync(fh.fileno())
        self.stdout.write(f'Backup written: {backup_file}')
        reversal_ref = f'REVERSAL_FAKE_DEP_{deposit.id}'
        with transaction.atomic():
            # Re-prove under the transaction before moving money.
            report2, deposit2, _ = inspect(account_id, asset, amount)
            if not report2['safe_to_reverse'] \
                    or deposit2.id != deposit.id:
                raise CommandError(
                    'STOP: state changed since dry-run proof: '
                    + '; '.join(report2['problems']))
            tx = reverse_transaction(
                ledger_tx.reference_id, reversal_ref)
            balance = Balance.objects.get(
                user_id=account_id, asset=asset,
                account_type='spot')
            AuditLog.objects.create(
                actor=None,
                action='FAKE_DEPOSIT_REVERSED',
                target_type='manual_deposit',
                target_identifier=str(deposit.id),
                target_account_id=account_id,
                metadata={
                    'reason': 'owner-approved 2026-12-31',
                    'asset': asset,
                    'amount': str(amount),
                    'original_reference_id':
                        ledger_tx.reference_id,
                    'reversal_reference_id': reversal_ref,
                    'reversal_transaction_id': str(tx.id),
                    'balance_before': report['balance_before'],
                    'balance_after': _row(
                        balance, ['total', 'available', 'locked']),
                    'backup_file': backup_file,
                })
        balance = Balance.objects.get(
            user_id=account_id, asset=asset, account_type='spot')
        self.stdout.write(json.dumps({
            'reversed': True,
            'reversal_reference_id': reversal_ref,
            'reversal_transaction_id': str(tx.id),
            'reversal_entries': [
                _row(e, ['id', 'user_id', 'account_type', 'asset',
                         'direction', 'amount'])
                for e in tx.ledgerentry_set.order_by('created_at')],
            'balance_after': _row(
                balance, ['total', 'available', 'locked']),
        }, indent=2, default=str))
