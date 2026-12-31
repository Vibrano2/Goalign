"""Cron entry point: settle due paper option positions.

Run every few minutes, for example:
  */5 * * * * cd ~/api.goaling.us && python manage.py settle_paper_options
Lazy settlement on read also covers users who open the page.
Paper USDT only: never touches real balances or the real ledger.
"""
from django.core.management.base import BaseCommand

from apps.trading.paper_options import settle_due_positions


class Command(BaseCommand):
    help = 'Settle expired paper option positions at intrinsic value.'

    def handle(self, *args, **options):
        settled = settle_due_positions()
        self.stdout.write(f'Settled {settled} paper option position(s).')
