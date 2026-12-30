# Destination-based OTP rate limiting (2026-12-30): dispatch events
# keyed by HMAC hash of the normalized destination.
# SQL mirror: sql/15-otp-dispatch-events.sql.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('authentication', '0006_member_vip'),
    ]

    operations = [
        migrations.CreateModel(
            name='OtpDispatchEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('channel', models.CharField(max_length=16)),
                ('purpose', models.CharField(max_length=32)),
                ('identifier_hash', models.CharField(max_length=64)),
                ('ip_hash', models.CharField(blank=True, default='', max_length=64)),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={
                'db_table': 'otp_dispatch_events',
                'indexes': [
                    models.Index(fields=['identifier_hash', 'created_at'], name='otp_dispatch_ident_created_idx'),
                ],
            },
        ),
    ]
