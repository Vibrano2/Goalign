"""Poller: re-verify pending deposits, credit at >= 3 confirmations.

Cron-ready, idempotent. Example (every 2 minutes):
    */2 * * * * cd /path/to/django_backend && python manage.py verify_pending_deposits
"""
from django.core.management.base import BaseCommand

from apps.payments.manual_deposits import verify_and_maybe_credit
from apps.payments.models import ManualDeposit


class Command(BaseCommand):
    help = 'Re-verify pending deposits on-chain; credit confirmed ones.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=100)

    def handle(self, *args, **options):
        pending = (ManualDeposit.objects
                   .filter(status='pending', credited=False)
                   .exclude(verification_status='failed')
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
