"""Reverse a referral reward when its VIP package is refunded.

There is no in-app VIP refund path yet, so this operator command is
the reversal hook: run it after refunding the package price.

    python manage.py reverse_referral_reward --activation 12 \
        --reason "VIP package refunded, ticket 123"

Dry-run by default; add --execute to post the reversal. Idempotent:
an already-reversed reward reports and changes nothing. Fails
honestly if the referrer no longer holds the USDT.
"""
from django.core.management.base import BaseCommand, CommandError

from apps.authentication.member import reverse_referral_reward
from apps.authentication.models import ReferralReward, VipActivation
from apps.ledger.services import InsufficientFunds


class Command(BaseCommand):
    help = 'Reverse the referral reward for a refunded VIP activation.'

    def add_arguments(self, parser):
        parser.add_argument('--activation', type=int, required=True)
        parser.add_argument('--reason', default='')
        parser.add_argument('--execute', action='store_true')

    def handle(self, *args, **options):
        activation = VipActivation.objects.filter(
            id=options['activation']).first()
        if activation is None:
            raise CommandError(
                f"No VIP activation {options['activation']}.")
        reward = ReferralReward.objects.filter(
            activation=activation).first()
        if reward is None:
            self.stdout.write('No referral reward for this activation.')
            return
        self.stdout.write(
            f'Reward {reward.id}: {reward.amount_usdt} USDT to '
            f'account {reward.referrer_id}, status {reward.status}.')
        if reward.status == ReferralReward.STATUS_REVERSED:
            self.stdout.write('Already reversed. Nothing to do.')
            return
        if not options['execute']:
            self.stdout.write('Dry run. Add --execute to reverse.')
            return
        try:
            reverse_referral_reward(
                activation, reason=options['reason'])
        except InsufficientFunds:
            raise CommandError(
                'Referrer no longer holds the reward USDT. '
                'Nothing was reversed.')
        activation.status = VipActivation.STATUS_REFUNDED
        activation.save(update_fields=['status'])
        self.stdout.write('Reward reversed, activation marked refunded.')
