# Referral rewards (2026-12-31): 10% of a referred user's VIP
# package price paid to the referrer, one row per activation.
# SQL mirror: sql/19-referral-rewards.sql.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('authentication', '0007_otp_dispatch_events'),
    ]

    operations = [
        migrations.CreateModel(
            name='ReferralReward',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('amount_usdt', models.DecimalField(decimal_places=8, max_digits=30)),
                ('status', models.CharField(default='paid', max_length=20)),
                ('ledger_reference', models.CharField(blank=True, default='', max_length=255)),
                ('reversal_reference', models.CharField(blank=True, default='', max_length=255)),
                ('reversal_reason', models.CharField(blank=True, default='', max_length=255)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('reversed_at', models.DateTimeField(blank=True, null=True)),
                ('activation', models.OneToOneField(db_constraint=False, on_delete=models.CASCADE, related_name='referral_reward', to='authentication.vipactivation')),
                ('referred', models.ForeignKey(db_constraint=False, on_delete=models.CASCADE, related_name='referral_rewards_generated', to='authentication.goalignaccount')),
                ('referrer', models.ForeignKey(db_constraint=False, on_delete=models.CASCADE, related_name='referral_rewards', to='authentication.goalignaccount')),
            ],
            options={
                'db_table': 'referral_rewards',
                'ordering': ('-created_at', '-id'),
            },
        ),
    ]
