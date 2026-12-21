# Move from the external auth provider to Django-native JWT auth:
# - GoalignAccount.firebase_uid is renamed to legacy_uid (state only:
#   the model is unmanaged; existing databases rename the column via
#   sql/03-jwt-auth-legacy-uid.sql).
# - GoalignProfile gains a direct link to its GoalignAccount, backfilled
#   from the old UID mapping, and drops its firebase_uid column.

import django.db.models.deletion
from django.db import migrations, models


def backfill_profile_accounts(apps, schema_editor):
    """Link profiles to accounts via the old UID, when the legacy
    `users` table/column is present (existing deployments). On fresh
    installs the table may not exist yet at migration time; there is
    nothing to backfill then."""
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'users' AND column_name = 'firebase_uid'
            """
        )
        if cursor.fetchone() is None:
            return
        cursor.execute(
            """
            UPDATE authentication_goalignprofile AS profile
            SET account_id = account.id
            FROM users AS account
            WHERE account.firebase_uid = profile.firebase_uid
              AND profile.account_id IS NULL
            """
        )


class Migration(migrations.Migration):

    dependencies = [
        ('authentication', '0002_goalignaccount'),
    ]

    operations = [
        migrations.RenameField(
            model_name='goalignaccount',
            old_name='firebase_uid',
            new_name='legacy_uid',
        ),
        migrations.AddField(
            model_name='goalignprofile',
            name='account',
            field=models.OneToOneField(
                blank=True,
                db_constraint=False,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='profile',
                to='authentication.goalignaccount',
            ),
        ),
        migrations.RunPython(
            backfill_profile_accounts, migrations.RunPython.noop
        ),
        migrations.RemoveField(
            model_name='goalignprofile',
            name='firebase_uid',
        ),
    ]
