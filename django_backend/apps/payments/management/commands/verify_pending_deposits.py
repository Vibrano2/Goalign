"""Poller: auto-detect deposits, re-verify pending, credit at >= 3.

Users do not submit txids for auto-detected pairs: each run first
scans assigned per-user addresses for incoming transfers, then
re-verifies pending deposits. Cron-ready and idempotent; rescanning
never duplicates or double-credits. Example (every 2 minutes):
    */2 * * * * cd /path/to/django_backend && python manage.py verify_pending_deposits
"""
from django.core.management.base import BaseCommand

from apps.payments.manual_deposits import (
    scan_deposit_addresses, verify_and_maybe_credit)
from apps.payments.models import ManualDeposit


class Command(BaseCommand):
    help = ('Auto-detect deposits to assigned addresses, re-verify '
            'pending deposits on-chain, credit confirmed ones.')

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=100)
        parser.add_argument('--no-scan', action='store_true',
                            help='Only re-verify pending deposits.')
        parser.add_argument('--scan-address-limit', type=int,
                            default=500)
        parser.add_argument('--scan-tx-limit', type=int, default=25)

    def handle(self, *args, **options):
        if not options['no_scan']:
            stats = scan_deposit_addresses(
                limit_addresses=options['scan_address_limit'],
                tx_limit=options['scan_tx_limit'])
            self.stdout.write('scan ' + ' '.join(
                f'{key}={value}' for key, value in stats.items()))
        pending = (ManualDeposit.objects
                   .filter(status='pending', credited=False)
                   .exclude(verification_status__in=('failed', 'admin_review'))
                   .order_by('created_at')[:options['limit']])
        checked = credited = failed = 0
        for dep in pending:
            checked += 1
            result = verify_and_maybe_credit(dep.id)
            if result is not None and result.credited:
                credited += 1
            elif result is not None \
                    and result.verification_status == 'failed':
                failed += 1
        self.stdout.write(
            f'checked={checked} credited={credited} failed={failed}')
