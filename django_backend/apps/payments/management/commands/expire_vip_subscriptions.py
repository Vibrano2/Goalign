"""Downgrade VIP subscriptions whose paid period has ended.

Run daily from cron, e.g.:
    15 3 * * *  cd /path/to/django_backend && python manage.py expire_vip_subscriptions

Only subscription-backed VIP is downgraded (cancelled / payment_failed
/ expired subscriptions past current_period_end). Admin-granted VIP
with no subscription record is never touched.
"""
from django.core.management.base import BaseCommand

from apps.payments.vip import expire_vip_subscriptions


class Command(BaseCommand):
    help = 'Downgrade expired VIP subscriptions to VIP 0.'

    def handle(self, *args, **options):
        downgraded = expire_vip_subscriptions()
        self.stdout.write(
            f'expire_vip_subscriptions: {downgraded} account(s) downgraded.')
