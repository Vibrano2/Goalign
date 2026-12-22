# On-chain deposit verification: per-user addresses, verification
# fields on ManualDeposit, and the (network, tx, output) unique
# constraint replacing the blanket tx-reference uniqueness (so
# different outputs of one tx paying different users can each be
# claimed, while one output can never be claimed twice).
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0006_remove_ivorypay_vip_models'),
    ]

    operations = [
        migrations.AlterField(
            model_name='manualdeposit',
            name='tx_reference_normalized',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='onchain_amount',
            field=models.DecimalField(
                blank=True, decimal_places=18, max_digits=40, null=True),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='output_index',
            field=models.IntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='output_indexes',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='confirmations',
            field=models.IntegerField(default=0),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='verification_status',
            field=models.CharField(
                choices=[
                    ('unverified', 'Unverified'),
                    ('pending_confirmation', 'Pending confirmation'),
                    ('verified', 'Verified'),
                    ('failed', 'Verification failed'),
                ],
                default='unverified', max_length=30),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='verification_reason',
            field=models.TextField(blank=True, default=''),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='verified_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='last_checked_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='destination_tag',
            field=models.BigIntegerField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name='manualdeposit',
            index=models.Index(
                fields=['network', 'tx_reference_normalized'],
                name='manual_depo_network_7e841e_idx'),
        ),
        migrations.AddConstraint(
            model_name='manualdeposit',
            constraint=models.UniqueConstraint(
                condition=models.Q(output_index__isnull=False),
                fields=('network', 'tx_reference_normalized',
                        'output_index'),
                name='uniq_deposit_network_tx_output'),
        ),
        migrations.CreateModel(
            name='UserDepositAddress',
            fields=[
                ('id', models.BigAutoField(primary_key=True,
                                          serialize=False)),
                ('asset', models.CharField(max_length=20)),
                ('network', models.CharField(max_length=50)),
                ('address', models.CharField(max_length=255)),
                ('destination_tag', models.BigIntegerField(
                    blank=True, null=True)),
                ('source', models.CharField(
                    choices=[('hd', 'HD derived (watch-only)'),
                             ('pool', 'Admin-provisioned pool')],
                    max_length=10)),
                ('derivation_index', models.BigIntegerField(
                    blank=True, null=True)),
                ('derivation_path', models.CharField(
                    blank=True, default='', max_length=50)),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('account', models.ForeignKey(
                    db_constraint=False,
                    on_delete=django.db.models.deletion.RESTRICT,
                    related_name='deposit_addresses',
                    to='authentication.goalignaccount')),
            ],
            options={
                'db_table': 'user_deposit_addresses',
                'indexes': [
                    models.Index(fields=['network', 'address'],
                                 name='user_deposi_network_c9c674_idx'),
                ],
                'constraints': [
                    models.UniqueConstraint(
                        fields=('account', 'asset', 'network'),
                        name='uniq_user_deposit_address_pair'),
                    models.UniqueConstraint(
                        fields=('asset', 'network', 'address'),
                        name='uniq_deposit_address_per_pair'),
                ],
            },
        ),
        migrations.CreateModel(
            name='DepositAddressPool',
            fields=[
                ('id', models.BigAutoField(primary_key=True,
                                          serialize=False)),
                ('asset', models.CharField(max_length=20)),
                ('network', models.CharField(max_length=50)),
                ('address', models.CharField(max_length=255)),
                ('destination_tag', models.BigIntegerField(
                    blank=True, null=True)),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('assigned_account', models.ForeignKey(
                    blank=True, db_constraint=False, null=True,
                    on_delete=django.db.models.deletion.RESTRICT,
                    related_name='pool_deposit_addresses',
                    to='authentication.goalignaccount')),
            ],
            options={
                'db_table': 'deposit_address_pool',
                'indexes': [
                    models.Index(
                        fields=['asset', 'network', 'assigned_account'],
                        name='deposit_add_asset_fa2246_idx'),
                ],
                'constraints': [
                    models.UniqueConstraint(
                        fields=('asset', 'network', 'address'),
                        name='uniq_pool_address_per_pair'),
                ],
            },
        ),
    ]
