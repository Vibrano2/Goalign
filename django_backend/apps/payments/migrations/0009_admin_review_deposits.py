from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0008_manualdeposit_channel'),
    ]

    operations = [
        migrations.AlterField(
            model_name='manualdeposit',
            name='tx_reference',
            field=models.CharField(blank=True, default='', max_length=255),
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
                ],
                default='unverified', max_length=30),
        ),
    ]
