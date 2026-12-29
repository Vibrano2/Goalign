"""Downgrade paid VIP activations past expiry (run from cron).

Admin-granted VIP has no expiry and is never touched. Lazy expiry on
VIP status / profile reads covers users between cron runs.
"""
from django.core.management.base import BaseCommand

from apps.authentication.member import expire_due_vip_activations


class Command(BaseCommand):
    help = 'Downgrade expired paid VIP activations to VIP 0.'

    def handle(self, *args, **options):
        count = expire_due_vip_activations()
        self.stdout.write(f'Downgraded {count} expired VIP account(s).')
