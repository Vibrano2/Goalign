from django.db import models
from django.contrib.auth.models import User


class GoalignAccount(models.Model):
    id = models.AutoField(primary_key=True)
    # External UID from the pre-JWT auth provider. Kept (nullable) so
    # legacy rows retain their old identifier; new accounts leave it null.
    legacy_uid = models.CharField(max_length=255, unique=True, null=True, blank=True)
    email = models.CharField(max_length=255, unique=True)
    password_hash = models.CharField(max_length=255, null=True, blank=True)
    display_name = models.CharField(max_length=255, null=True, blank=True)
    vip_level = models.IntegerField(default=0)
    is_admin = models.BooleanField(default=False)
    kyc_status = models.CharField(max_length=20, default='unverified')
    web3_eth_address = models.CharField(max_length=255, null=True, blank=True)
    web3_sol_address = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = 'users'

    def __str__(self):
        return f"{self.email} ({self.display_name or 'No name'})"


class GoalignProfile(models.Model):
    """Links a Django auth user (JWT identity) to its Goalign account."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='goalign_profile')
    # db_constraint=False: GoalignAccount is unmanaged (its `users` table is
    # created by the SQL schema, not Django migrations), so a database-level
    # FK would break migration ordering on fresh installs.
    account = models.OneToOneField(
        GoalignAccount,
        on_delete=models.CASCADE,
        related_name='profile',
        null=True,
        blank=True,
        db_constraint=False,
    )

    def __str__(self):
        return f"{self.user.username} (account {self.account_id})"


class AccountSecurity(models.Model):
    """Email OTP verification and TOTP 2FA state for users and admins."""

    account = models.OneToOneField(
        GoalignAccount,
        on_delete=models.CASCADE,
        related_name='security',
        db_constraint=False,
    )
    email_verified = models.BooleanField(default=False)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    # OTPs are stored only as HMAC hashes, separated by purpose so an
    # email-verification code can never be replayed as a reset code.
    # Attempts/last-sent drive per-account lockout and resend cooldown.
    email_verify_otp_hash = models.CharField(max_length=64, blank=True, default='')
    email_verify_otp_expires_at = models.DateTimeField(null=True, blank=True)
    email_verify_otp_attempts = models.PositiveSmallIntegerField(default=0)
    email_verify_otp_last_sent_at = models.DateTimeField(null=True, blank=True)
    password_reset_otp_hash = models.CharField(max_length=64, blank=True, default='')
    password_reset_otp_expires_at = models.DateTimeField(null=True, blank=True)
    password_reset_otp_attempts = models.PositiveSmallIntegerField(default=0)
    password_reset_otp_last_sent_at = models.DateTimeField(null=True, blank=True)
    totp_secret = models.CharField(max_length=64, blank=True, default='')
    # Pending secret from an in-progress setup/re-setup. It only
    # replaces totp_secret after enable succeeds, so starting a
    # re-setup never locks the user out of the current authenticator.
    totp_pending_secret = models.CharField(max_length=64, blank=True, default='')
    totp_failed_attempts = models.PositiveSmallIntegerField(default=0)
    totp_locked_until = models.DateTimeField(null=True, blank=True)
    totp_enabled = models.BooleanField(default=False)
    totp_enabled_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'account_security'

    def __str__(self):
        return f"security account={self.account_id} email={self.email_verified} 2fa={self.totp_enabled}"
