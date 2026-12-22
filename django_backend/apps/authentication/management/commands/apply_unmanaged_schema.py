"""Apply sql/cpanel_full_schema.sql (unmanaged tables) via Django.

Run AFTER `manage.py migrate` on a fresh database. The bundle is
idempotent (CREATE TABLE/INDEX IF NOT EXISTS), so re-running on every
deploy (Railway preDeployCommand) is safe. Avoids needing psql on
the host. Do not use to upgrade a pre-existing old-schema DB whose
users table predates legacy_uid -- that needs the numbered SQL path.
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = 'Apply sql/cpanel_full_schema.sql (idempotent unmanaged schema)'

    def handle(self, *args, **options):
        path = Path(settings.BASE_DIR) / 'sql' / 'cpanel_full_schema.sql'
        sql = path.read_text()
        with connection.cursor() as cursor:
            cursor.execute(sql)
        self.stdout.write(self.style.SUCCESS(f'Applied {path.name}'))
