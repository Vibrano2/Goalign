# Audit v2 H4/M4: manual-deposit replay protection + verified amount.
#
# Adds tx_reference_normalized (unique), verified_amount and the
# destination_address snapshot. Existing rows are backfilled with the
# normalized reference; where the same reference was already claimed
# more than once (the replay hole this closes), the earliest claim
# keeps the normalized value and later duplicates are left NULL so the
# unique index can be created -- they remain visible for admin review
# and no new claim of that reference can be submitted.
import re

from django.db import migrations, models

_HEX64_RE = re.compile(r'^(0x)?[0-9a-fA-F]{64}$')


def _normalize(reference):
    ref = re.sub(r'\s+', '', str(reference or '').strip())
    if _HEX64_RE.match(ref):
        return ref.lower().removeprefix('0x')
    return ref


def backfill_normalized(apps, schema_editor):
    ManualDeposit = apps.get_model('payments', 'ManualDeposit')
    seen = set()
    for dep in ManualDeposit.objects.order_by('created_at', 'id'):
        normalized = _normalize(dep.tx_reference)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        dep.tx_reference_normalized = normalized
        dep.save(update_fields=['tx_reference_normalized'])


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0004_depositaddressconfig'),
    ]

    operations = [
        migrations.AddField(
            model_name='manualdeposit',
            name='verified_amount',
            field=models.DecimalField(
                blank=True, decimal_places=8, max_digits=30, null=True),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='tx_reference_normalized',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
        migrations.AddField(
            model_name='manualdeposit',
            name='destination_address',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.RunPython(backfill_normalized, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='manualdeposit',
            name='tx_reference_normalized',
            field=models.CharField(
                blank=True, max_length=255, null=True, unique=True),
        ),
    ]
