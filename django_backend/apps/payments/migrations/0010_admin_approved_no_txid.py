from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0009_admin_review_deposits'),
    ]

    operations = [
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
                ],
                default='unverified', max_length=30),
        ),
    ]
