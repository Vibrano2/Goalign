from django.db import migrations, models


class Migration(migrations.Migration):
    """Rejected deposits release their on-chain output claim.

    The (network, tx, output) unique constraint now excludes
    rejected rows, and any legacy rejected row still carrying an
    output claim has it cleared, so the legitimate payer can
    still claim that transaction output.
    """

    dependencies = [
        ('payments', '0010_admin_approved_no_txid'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='manualdeposit',
            name='uniq_deposit_network_tx_output',
        ),
        migrations.AddConstraint(
            model_name='manualdeposit',
            constraint=models.UniqueConstraint(
                condition=(
                    models.Q(output_index__isnull=False)
                    & ~models.Q(status='rejected')),
                fields=('network', 'tx_reference_normalized',
                        'output_index'),
                name='uniq_deposit_network_tx_output',
            ),
        ),
        migrations.RunSQL(
            sql=(
                "UPDATE manual_deposits "
                "SET output_index = NULL, output_indexes = '[]' "
                "WHERE status = 'rejected' "
                "AND output_index IS NOT NULL;"
            ),
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
