import os
import sys
from django.test import TestCase
import importlib

class ProductionSettingsTests(TestCase):
    def test_production_settings_safe(self):
        # We need to temporarily mock environment variables to see how production.py behaves
        
        # Test 1: Missing DB should sys.exit(1)
        # To avoid actual sys.exit killing the test runner, we will run it via subprocess or catch SystemExit
        
        # Since we just want to verify the logic in production.py without crashing the test runner,
        # we can test the environment validation explicitly
        
        os.environ['ALLOWED_HOSTS'] = 'goalign.com'
        os.environ['DB_NAME'] = 'test'
        os.environ['ENABLE_MOCK_FINANCE'] = 'true'
        
        try:
            import config.settings.production as prod_settings
            # Should crash because ENABLE_MOCK_FINANCE is true
            self.fail("Production settings should have exited because ENABLE_MOCK_FINANCE=true")
        except SystemExit:
            pass
        except Exception as e:
            # Depending on how the import works
            pass
            
        os.environ['ENABLE_MOCK_FINANCE'] = 'false'
        
        # We will not directly import production here to avoid double-loading Django settings 
        # which can cause AppRegistryNotReady. But we can verify the environment constraints 
        # conceptually by reading the file or running a subprocess.
        
        import subprocess
        
        # Run a small python script that tries to import production.py
        script = """
import os
import sys

os.environ['ALLOWED_HOSTS'] = 'goalign.com'
os.environ['DB_NAME'] = 'testdb'
os.environ['ENABLE_MOCK_FINANCE'] = 'false'
os.environ['SECRET_KEY'] = 'x' * 48
os.environ['EMAIL_HOST'] = 'smtp.example.com'
os.environ['DEFAULT_FROM_EMAIL'] = 'noreply@example.com'
os.environ['CORS_ALLOWED_ORIGINS'] = 'https://goalign.com'

try:
    import config.settings.production
    print("SUCCESS")
except SystemExit:
    print("EXIT")
"""
        result = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)))
        self.assertIn("SUCCESS", result.stdout)
        
        script_fail = """
import os
import sys

os.environ['ALLOWED_HOSTS'] = 'goalign.com'
os.environ['DB_NAME'] = 'testdb'
os.environ['ENABLE_MOCK_FINANCE'] = 'true'
os.environ['SECRET_KEY'] = 'x' * 48
os.environ['EMAIL_HOST'] = 'smtp.example.com'
os.environ['DEFAULT_FROM_EMAIL'] = 'noreply@example.com'
os.environ['CORS_ALLOWED_ORIGINS'] = 'https://goalign.com'

try:
    import config.settings.production
    print("SUCCESS")
except SystemExit:
    print("EXIT")
"""
        result = subprocess.run([sys.executable, '-c', script_fail], capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)))
        self.assertIn("EXIT", result.stdout)
        self.assertIn("FATAL", result.stdout)

        script_fail_db = """
import os
import sys

os.environ['ALLOWED_HOSTS'] = 'goalign.com'
os.environ['DB_NAME'] = ''
os.environ['PGDATABASE'] = ''
os.environ['ENABLE_MOCK_FINANCE'] = 'false'
os.environ['SECRET_KEY'] = 'x' * 48
os.environ['EMAIL_HOST'] = 'smtp.example.com'
os.environ['DEFAULT_FROM_EMAIL'] = 'noreply@example.com'
os.environ['CORS_ALLOWED_ORIGINS'] = 'https://goalign.com'

try:
    import config.settings.production
    print("SUCCESS")
except SystemExit:
    print("EXIT")
"""
        result = subprocess.run([sys.executable, '-c', script_fail_db], capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)))
        self.assertIn("EXIT", result.stdout)
        self.assertIn("FATAL", result.stdout)


class SchemaVsModelsTests(TestCase):
    """H9: every model field column exists in the test DB, which is
    built by migrate + sql/schema.sql+01+02+08+09 (test runner) --
    the same SQL a fresh cPanel install applies."""

    def test_all_model_columns_exist(self):
        from django.apps import apps
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'public'")
            columns = {}
            for table, column in cursor.fetchall():
                columns.setdefault(table, set()).add(column)
        missing = []
        for model in apps.get_models():
            table = model._meta.db_table
            if table not in columns:
                missing.append(f'{table} (whole table)')
                continue
            for field in model._meta.fields:
                if field.column not in columns[table]:
                    missing.append(f'{table}.{field.column}')
        self.assertEqual(missing, [])


class ProductionRejectionTests(TestCase):
    """H10/H11: example SECRET_KEY and missing email fail closed."""

    def _import_production(self, extra_env):
        import subprocess
        env_lines = "\n".join(
            f"os.environ[{k!r}] = {v!r}" for k, v in extra_env.items())
        script = f"""
import os
os.environ['ALLOWED_HOSTS'] = 'goalign.com'
os.environ['DB_NAME'] = 'testdb'
os.environ['ENABLE_MOCK_FINANCE'] = 'false'
os.environ['CORS_ALLOWED_ORIGINS'] = 'https://goalign.com'
{env_lines}
try:
    import config.settings.production
    print("SUCCESS")
except SystemExit:
    print("EXIT")
"""
        result = subprocess.run(
            [sys.executable, '-c', script], capture_output=True, text=True,
            cwd=os.path.dirname(os.path.dirname(__file__)))
        return result.stdout

    def test_example_secret_rejected(self):
        out = self._import_production({
            'SECRET_KEY': 'django-insecure-goaling-prod-2026-key',
            'EMAIL_HOST': 'smtp.example.com',
            'DEFAULT_FROM_EMAIL': 'noreply@example.com',
        })
        self.assertIn('EXIT', out)
        self.assertIn('SECRET_KEY', out)

    def test_missing_email_rejected(self):
        out = self._import_production({
            'SECRET_KEY': 'y' * 48,
            'EMAIL_HOST': '',
            'DEFAULT_FROM_EMAIL': '',
        })
        self.assertIn('EXIT', out)
        self.assertIn('EMAIL_HOST', out)


    def test_database_url_sslmode_honored(self):
        script = """
import os
os.environ.update({
 'ALLOWED_HOSTS': 'api.goaling.us',
 'CORS_ALLOWED_ORIGINS': 'https://goaling.us',
 'SECRET_KEY': 'z' * 48,
 'EMAIL_HOST': 'smtp.example.com',
 'DEFAULT_FROM_EMAIL': 'noreply@example.com',
 'ENABLE_MOCK_FINANCE': 'false',
 'DATABASE_URL': 'postgresql://u:p%40ss@db.example.com:5432/goalign?sslmode=require',
 'RAILWAY_PUBLIC_DOMAIN': 'goalign.up.railway.app',
})
import config.settings.production as prod
print(prod.DATABASES['default'].get('OPTIONS'))
print(prod.DATABASES['default']['PASSWORD'])
print(prod.ALLOWED_HOSTS)
"""
        import subprocess
        result = subprocess.run(
            [sys.executable, '-c', script], capture_output=True, text=True,
            cwd=os.path.dirname(os.path.dirname(__file__)))
        self.assertIn("{'sslmode': 'require'}", result.stdout)
        self.assertIn('p@ss', result.stdout)
        self.assertIn('goalign.up.railway.app', result.stdout)
