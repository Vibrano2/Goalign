"""Read-only audit of past deposits against on-chain data.

For every ManualDeposit, re-runs the verifier against the
destination address snapshot and reports deposits that fail the
current checks (tx does not pay that address, block hash, amount
mismatch, credited without on-chain proof), plus withdrawals by
the same account after the deposit. NEVER changes balances or
statuses; output only, for operator review/approval.

Usage:
    python manage.py audit_deposit_verification [--json]
"""
import json

from django.core.management.base import BaseCommand

from apps.payments.models import ManualDeposit
from apps.payments.verification import verify_deposit_tx
from apps.wallets.models import WithdrawalRequest


class Command(BaseCommand):
    help = 'Read-only: list past deposits failing on-chain checks.'

    def add_arguments(self, parser):
        parser.add_argument('--json', action='store_true')

    def handle(self, *args, **options):
        rows = []
        for dep in ManualDeposit.objects.order_by('created_at'):
            result = verify_deposit_tx(
                dep.asset, dep.network, dep.tx_reference,
                dep.destination_address,
                destination_tag=dep.destination_tag)
            problems = []
            if result.outcome == 'failed':
                problems.append(result.reason)
            elif result.outcome == 'transient':
                problems.append(
                    f'could not verify now: {result.reason}')
            else:
                if result.amount is not None \
                        and dep.verified_amount is not None \
                        and result.amount < dep.verified_amount:
                    problems.append(
                        f'credited {dep.verified_amount} but on-chain '
                        f'output to destination is {result.amount}')
                if dep.credited and dep.onchain_amount is None:
                    problems.append(
                        'credited before on-chain verification existed; '
                        'attribution was to a shared address')
            if dep.credited and result.outcome != 'verified':
                problems.append('CREDITED but does not pass verification')
            withdrawals = list(
                WithdrawalRequest.objects.filter(
                    user_id=dep.account_id,
                    created_at__gte=dep.created_at)
                .order_by('created_at')
                .values('id', 'asset', 'amount', 'network', 'status',
                        'created_at'))
            for withdrawal in withdrawals:
                withdrawal['amount'] = str(withdrawal['amount'])
                withdrawal['created_at'] = \
                    withdrawal['created_at'].isoformat()
            rows.append({
                'deposit_id': str(dep.id),
                'account_id': dep.account_id,
                'asset': dep.asset, 'network': dep.network,
                'claimed_amount': str(dep.amount),
                'credited_amount': (
                    str(dep.verified_amount)
                    if dep.verified_amount is not None else None),
                'tx_reference': dep.tx_reference,
                'destination_address': dep.destination_address,
                'status': dep.status, 'credited': dep.credited,
                'created_at': dep.created_at.isoformat(),
                'verification_outcome': result.outcome,
                'onchain_amount': (
                    str(result.amount)
                    if result.amount is not None else None),
                'confirmations': result.confirmations,
                'problems': problems,
                'related_withdrawals': withdrawals,
            })
        failing = [r for r in rows if r['problems']]
        if options['json']:
            self.stdout.write(json.dumps(
                {'total': len(rows), 'failing': failing}, indent=2))
            return
        self.stdout.write(
            f'{len(rows)} deposit(s), {len(failing)} failing checks')
        for row in failing:
            self.stdout.write(
                f"- {row['created_at']} account={row['account_id']} "
                f"{row['asset']}/{row['network']} "
                f"claimed={row['claimed_amount']} "
                f"credited={row['credited_amount']} "
                f"status={row['status']} tx={row['tx_reference']}")
            for problem in row['problems']:
                self.stdout.write(f'    ! {problem}')
            for withdrawal in row['related_withdrawals']:
                self.stdout.write(
                    f"    withdrawal #{withdrawal['id']} "
                    f"{withdrawal['amount']} {withdrawal['asset']} "
                    f"{withdrawal['status']} {withdrawal['created_at']}")
