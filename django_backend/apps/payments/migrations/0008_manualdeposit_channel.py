from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0007_deposit_verification'),
    ]

    operations = [
        migrations.AddField(
            model_name='manualdeposit',
            name='channel',
            field=models.CharField(
                choices=[('per_user', 'Per-user address'),
                         ('shared', 'Shared platform address')],
                default='per_user', max_length=20),
        ),
    ]
