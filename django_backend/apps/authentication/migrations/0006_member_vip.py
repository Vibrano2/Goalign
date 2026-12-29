# Mine + Activate VIP (2026-12-29): member profiles (referral code,
# safe password hash, paid-VIP expiry) and VIP activation records.
# SQL mirror: sql/14-member-vip.sql.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('authentication', '0005_otp_purpose_hash_attempts_totp_pending'),
    ]

    operations = [
        migrations.CreateModel(
            name='MemberProfile',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('referral_code', models.CharField(max_length=16, unique=True)),
                ('safe_password_hash', models.CharField(blank=True, default='', max_length=255)),
                ('safe_failed_attempts', models.PositiveSmallIntegerField(default=0)),
                ('safe_locked_until', models.DateTimeField(blank=True, null=True)),
                ('vip_source', models.CharField(blank=True, default='', max_length=20)),
                ('vip_expires_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('account', models.OneToOneField(db_constraint=False, on_delete=django.db.models.deletion.CASCADE, related_name='member_profile', to='authentication.goalignaccount')),
                ('referred_by', models.ForeignKey(blank=True, db_constraint=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='referrals', to='authentication.goalignaccount')),
            ],
            options={
                'db_table': 'member_profiles',
            },
        ),
        migrations.CreateModel(
            name='VipActivation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('level', models.PositiveSmallIntegerField()),
                ('price_usdt', models.DecimalField(decimal_places=8, max_digits=30)),
                ('daily_transfer_limit', models.DecimalField(decimal_places=2, max_digits=30)),
                ('monthly_transfer_limit', models.DecimalField(decimal_places=2, max_digits=30)),
                ('validity_days', models.PositiveSmallIntegerField()),
                ('status', models.CharField(default='active', max_length=20)),
                ('idempotency_key', models.CharField(max_length=255)),
                ('ledger_reference', models.CharField(blank=True, default='', max_length=255)),
                ('activated_at', models.DateTimeField(auto_now_add=True)),
                ('expires_at', models.DateTimeField()),
                ('account', models.ForeignKey(db_constraint=False, on_delete=django.db.models.deletion.CASCADE, related_name='vip_activations', to='authentication.goalignaccount')),
            ],
            options={
                'db_table': 'vip_activations',
                'ordering': ('-activated_at', '-id'),
                'unique_together': {('account', 'idempotency_key')},
            },
        ),
    ]
