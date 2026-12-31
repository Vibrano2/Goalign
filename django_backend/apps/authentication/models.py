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


class MemberProfile(models.Model):
    """Mine/VIP member state for one Goalign account (2026-12-29).

    Holds the referral code/link, the hashed safe (fund) password and
    the paid-VIP expiry. Admin-granted VIP lives only on
    GoalignAccount.vip_level with vip_source='' and no expiry, so the
    expiry job/lazy downgrade never touches it. db_constraint=False
    like AccountSecurity because GoalignAccount is unmanaged.
    """

    account = models.OneToOneField(
        GoalignAccount,
        on_delete=models.CASCADE,
        related_name='member_profile',
        db_constraint=False,
    )
    referral_code = models.CharField(max_length=16, unique=True)
    referred_by = models.ForeignKey(
        GoalignAccount,
        on_delete=models.SET_NULL,
        related_name='referrals',
        null=True,
        blank=True,
        db_constraint=False,
    )
    # Django password hash (make_password), never plaintext.
    safe_password_hash = models.CharField(max_length=255, blank=True, default='')
    safe_failed_attempts = models.PositiveSmallIntegerField(default=0)
    safe_locked_until = models.DateTimeField(null=True, blank=True)
    # 'activation' when vip_level came from a paid VipActivation;
    # '' for admin-granted / no VIP.
    vip_source = models.CharField(max_length=20, blank=True, default='')
    vip_expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'member_profiles'

    def __str__(self):
        return f"member account={self.account_id} code={self.referral_code}"


class VipActivation(models.Model):
    """One paid VIP package activation (price debited in USDT spot)."""

    STATUS_ACTIVE = 'active'
    STATUS_EXPIRED = 'expired'
    STATUS_SUPERSEDED = 'superseded'
    STATUS_REFUNDED = 'refunded'

    account = models.ForeignKey(
        GoalignAccount,
        on_delete=models.CASCADE,
        related_name='vip_activations',
        db_constraint=False,
    )
    level = models.PositiveSmallIntegerField()
    price_usdt = models.DecimalField(max_digits=30, decimal_places=8)
    daily_transfer_limit = models.DecimalField(max_digits=30, decimal_places=2)
    monthly_transfer_limit = models.DecimalField(max_digits=30, decimal_places=2)
    validity_days = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=20, default=STATUS_ACTIVE)
    # Client-supplied, unique per account: a double-tap/retry with the
    # same key returns the original activation instead of re-charging.
    idempotency_key = models.CharField(max_length=255)
    ledger_reference = models.CharField(max_length=255, blank=True, default='')
    activated_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        db_table = 'vip_activations'
        unique_together = (('account', 'idempotency_key'),)
        ordering = ('-activated_at', '-id')

    def __str__(self):
        return f"VIP{self.level} account={self.account_id} {self.status}"


class ReferralReward(models.Model):
    """10% of a referred user's VIP package price, paid in USDT spot
    to the referrer on activation (owner defaults 2026-12-31).

    One row per activation (unique), so a retried purchase can never
    pay twice. Reversed (never deleted) when the activation is
    refunded/reversed by an admin.
    """

    STATUS_PAID = 'paid'
    STATUS_REVERSED = 'reversed'

    activation = models.OneToOneField(
        VipActivation,
        on_delete=models.CASCADE,
        related_name='referral_reward',
        db_constraint=False,
    )
    referrer = models.ForeignKey(
        GoalignAccount,
        on_delete=models.CASCADE,
        related_name='referral_rewards',
        db_constraint=False,
    )
    referred = models.ForeignKey(
        GoalignAccount,
        on_delete=models.CASCADE,
        related_name='referral_rewards_generated',
        db_constraint=False,
    )
    amount_usdt = models.DecimalField(max_digits=30, decimal_places=8)
    status = models.CharField(max_length=20, default=STATUS_PAID)
    ledger_reference = models.CharField(max_length=255, blank=True, default='')
    reversal_reference = models.CharField(
        max_length=255, blank=True, default='')
    reversal_reason = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    reversed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'referral_rewards'
        ordering = ('-created_at', '-id')

    def __str__(self):
        return (f"reward {self.amount_usdt} USDT to "
                f"account={self.referrer_id} {self.status}")


class OtpDispatchEvent(models.Model):
    """One reserved OTP/code dispatch to a destination (2026-12-30).

    Destination rate limiting: max 3 dispatches per normalized
    destination (email, or phone E.164 when SMS exists) per rolling
    60 minutes across all purposes/accounts/IPs, enforced in
    otp_rate_limit.reserve_otp_dispatch under Postgres advisory
    locks. Only HMAC hashes of destination/IP are stored; rows older
    than the window are deleted opportunistically on the next
    reservation for that destination.
    """

    channel = models.CharField(max_length=16)
    purpose = models.CharField(max_length=32)
    identifier_hash = models.CharField(max_length=64)
    ip_hash = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'otp_dispatch_events'
        indexes = [
            models.Index(
                fields=['identifier_hash', 'created_at'],
                name='otp_dispatch_ident_created_idx'),
        ]

    def __str__(self):
        return f"otp {self.channel} {self.purpose} {self.created_at:%Y-%m-%d %H:%M}"
