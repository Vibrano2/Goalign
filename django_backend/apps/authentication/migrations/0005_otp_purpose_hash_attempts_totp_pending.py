# Audit v2 C1/H2/M5: purpose-separated hashed OTPs with per-account
# attempt limits and resend cooldown, pending TOTP secret for
# setup/re-setup, and per-account TOTP failure lockout. The old
# plaintext shared OTP column is dropped, invalidating any live codes.

from django.db import migrations, models


def move_unenabled_secret_to_pending(apps, schema_editor):
    AccountSecurity = apps.get_model('authentication', 'AccountSecurity')
    for sec in AccountSecurity.objects.filter(totp_enabled=False).exclude(
            totp_secret=''):
        sec.totp_pending_secret = sec.totp_secret
        sec.totp_secret = ''
        sec.save(update_fields=['totp_pending_secret', 'totp_secret'])


class Migration(migrations.Migration):

    dependencies = [
        ('authentication', '0004_accountsecurity'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='accountsecurity',
            name='email_otp_code',
        ),
        migrations.RemoveField(
            model_name='accountsecurity',
            name='email_otp_expires_at',
        ),
        migrations.AddField(
            model_name='accountsecurity',
            name='email_verify_otp_hash',
            field=models.CharField(blank=True, default='', max_length=64),
        ),
        migrations.AddField(
            model_name='accountsecurity',
            name='email_verify_otp_expires_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='accountsecurity',
            name='email_verify_otp_attempts',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='accountsecurity',
            name='email_verify_otp_last_sent_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='accountsecurity',
            name='password_reset_otp_hash',
            field=models.CharField(blank=True, default='', max_length=64),
        ),
        migrations.AddField(
            model_name='accountsecurity',
            name='password_reset_otp_expires_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='accountsecurity',
            name='password_reset_otp_attempts',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='accountsecurity',
            name='password_reset_otp_last_sent_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='accountsecurity',
            name='totp_pending_secret',
            field=models.CharField(blank=True, default='', max_length=64),
        ),
        migrations.AddField(
            model_name='accountsecurity',
            name='totp_failed_attempts',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='accountsecurity',
            name='totp_locked_until',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(
            move_unenabled_secret_to_pending,
            migrations.RunPython.noop,
        ),
    ]
