from django.db import migrations, models


class Migration(migrations.Migration):
    """Maker-checker state for no-txid deposit approvals.

    The first admin records amount + reason; nothing credits until
    a second, distinct admin approves the same amount. Adds the
    first-approver columns and the awaiting_second_approval
    verification status choice.
    """

    dependencies = [
        ('payments', '0011_rejected_deposit_unburn_output'),
    ]

    operations = [
        migrations.AddField(
            model_name='manualdeposit',
            name='no_txid_first_approver_id',
            field=models.BigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='no_txid_first_approver_email',
            field=models.CharField(blank=True, default='',
                                   max_length=255),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='no_txid_first_amount',
            field=models.DecimalField(blank=True, decimal_places=8,
                                      max_digits=30, null=True),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='no_txid_first_reason',
            field=models.TextField(blank=True, default=''),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='no_txid_first_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='manualdeposit',
            name='verification_status',
            field=models.CharField(
                choices=[
                    ('unverified', 'Unverified'),
                    ('pending_confirmation', 'Pending confirmation'),
                    ('verified', 'Verified'),
                    ('failed', 'Verification failed'),
                    ('admin_review', 'Pending admin review'),
                    ('admin_approved',
                     'Approved by admin (no txid)'),
                    ('awaiting_second_approval',
                     'No-txid approval awaiting second admin'),
                ],
                default='unverified', max_length=30),
        ),
    ]
