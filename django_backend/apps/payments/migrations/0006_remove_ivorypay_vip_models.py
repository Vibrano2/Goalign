# Remove the provider-payment / VIP-subscription models from Django
# state WITHOUT dropping their tables: existing databases may hold
# historical payment records that must not be destroyed by a deploy.
# The tables (ivorypay_payments, ivorypay_webhook_events,
# ivorypay_permanent_addresses, vip_plans, vip_subscriptions) become
# orphaned; sql/09-ivorypay-removal.sql documents the optional manual
# DROP after export/backup. Fresh installs never create usable code
# paths for them (0001/0002 still create the empty tables on migrate;
# 09 can drop them).
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0005_manual_deposit_hardening'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.DeleteModel(name='IvorypayPayment'),
                migrations.DeleteModel(name='IvorypayWebhookEvent'),
                migrations.DeleteModel(name='IvorypayPermanentAddress'),
                migrations.DeleteModel(name='VipPlan'),
                migrations.DeleteModel(name='VipSubscription'),
            ],
            database_operations=[],
        ),
    ]
